import LeanCompiler.Language
import Engine.Elf

namespace LeanCompiler

private structure Build where
  code : Array Engine.Instruction := #[]
  nodes : Nat := 0
  slots : Nat := 0

private abbrev M := StateT Build (Except String)

private def visit (depth : Nat) : M Unit := do
  let s ← get
  if depth > 64 || s.nodes ≥ 2048 then throw "source exceeds depth or node limit"
  set { s with nodes := s.nodes + 1 }

private def slot (index : Nat) : M Int := do
  if index ≥ 512 then throw "compiler scratch exceeds one 4 KiB frame"
  modify fun s => { s with slots := max s.slots (index + 1) }
  return -Int.ofNat ((index + 1) * 8)

private def emit (op : Engine.Op) (dst src : Nat := 0)
    (offset imm : Int := 0) : M Nat := do
  let s ← get
  if s.code.size ≥ 4096 then throw "compiled program exceeds 4096 instructions"
  set { s with code := s.code.push ⟨op, dst, src, offset, imm⟩ }
  return s.code.size

private def target (index pc : Nat) : M Unit := do
  let s ← get
  let some i := s.code[index]? | throw "missing branch fixup"
  set { s with code := s.code.set! index { i with offset := (pc : Int) - index - 1 } }

private def save (reg index : Nat) : M Unit := do
  let _ ← emit .store64 10 reg (← slot index)

private def restore (reg index : Nat) : M Unit := do
  let _ ← emit .load64 reg 10 (← slot index)

private def literal (value : UInt64) : M Unit := do
  let v := value.toNat
  if v ≤ 2147483647 then
    let _ ← emit .movImm 0 0 0 v
  else if v ≥ 18446744071562067968 then
    let _ ← emit .movImm 0 0 0 ((v : Int) - 18446744073709551616)
  else
    -- No lddw dependency: materialize both halves without sign-extension leakage.
    let _ ← emit .movImm 0 0 0 (Engine.signed (v % 4294967296) 32)
    let _ ← emit .lshImm 0 0 0 32
    let _ ← emit .rshImm 0 0 0 32
    let _ ← emit .movImm 2 0 0 (Engine.signed (v / 4294967296) 32)
    let _ ← emit .lshImm 2 0 0 32
    let _ ← emit .orReg 0 2

private def binaryOp : Binary → Engine.Op
  | .add => .addReg | .sub => .subReg | .mul => .mulReg
  | .div => .divReg | .mod => .modReg | .bitOr => .orReg
  | .bitAnd => .andReg | .bitXor => .xorReg
  | .shl => .lshReg | .shr => .rshReg | .sar => .arshReg

private def branchOp : Comparison → Engine.Op
  | .eq => .eqReg | .ne => .neReg | .lt => .ltReg | .le => .leReg
  | .gt => .gtReg | .ge => .geReg | .slt => .sltReg | .sle => .sleReg
  | .sgt => .sgtReg | .sge => .sgeReg | .bits => .setReg

private def expression (e : Expr n) (temp depth : Nat) : M Unit := do
  visit depth
  match e with
  | .const v => literal v
  | .var i => restore 0 i.val
  | .binary op a b =>
    expression a temp (depth + 1)
    save 0 temp
    expression b (temp + 1) (depth + 1)
    restore 2 temp
    let _ ← emit (binaryOp op) 2 0
    let _ ← emit .movReg 0 2
  | .load64 offset =>
    expression offset temp (depth + 1)
    -- Guard before adding the VM base: a wrapping offset must never reach stack/data.
    let _ ← emit .leImm 0 0 2 65528
    let _ ← emit .movImm 2 0 0 (-1)
    let _ ← emit .load64 0 2
    let _ ← emit .movReg 2 1
    let _ ← emit .addReg 2 0
    let _ ← emit .load64 0 2

private def statement (s : Stmt n) (temp depth : Nat) : M Unit := do
  visit depth
  match s with
  | .skip => pure ()
  | .assign i e => expression e temp (depth + 1); save 0 i.val
  | .store64 offset value =>
    expression offset temp (depth + 1)
    save 0 temp
    expression value (temp + 1) (depth + 1)
    restore 2 temp
    let _ ← emit .leImm 2 0 2 65528
    let _ ← emit .movImm 3 0 0 (-1)
    let _ ← emit .store64 3 0
    let _ ← emit .addReg 2 1
    let _ ← emit .store64 2 0
  | .seq a b => statement a temp (depth + 1); statement b temp (depth + 1)
  | .ite c yes no =>
    expression c.left temp (depth + 1)
    save 0 temp
    expression c.right (temp + 1) (depth + 1)
    restore 2 temp
    let branch ← emit (branchOp c.op) 2 0
    statement no temp (depth + 1)
    let done ← emit .jump
    target branch (← get).code.size
    statement yes temp (depth + 1)
    target done (← get).code.size
  | .repeat count body =>
    if count > 16 then throw "repeat count exceeds 16"
    let _ ← emit .movImm 0 0 0 count
    save 0 temp
    let start := (← get).code.size
    restore 0 temp
    let done ← emit .eqImm
    let _ ← emit .subImm 0 0 0 1
    save 0 temp
    statement body (temp + 1) (depth + 1)
    let back ← emit .jump
    target back start
    target done (← get).code.size
  | .ret code =>
    expression code temp (depth + 1)
    let _ ← emit .exit

structure Compiled where
  bytecode : ByteArray
  elf : ByteArray
  instructions : Nat
  stackBytes : Nat

/-- Compile the explicit typed language, not arbitrary Lean functions or expressions. -/
def compile (program : Stmt n) : Except String Compiled := do
  if n > 64 then throw "program exceeds 64 locals"
  let action : M Unit := do
    statement program n 0
    let _ ← emit .movImm
    let _ ← emit .exit
  let (_, built) ← action.run {}
  let bytecode ← Engine.assemble built.code
  let elf ← Engine.Elf.pack bytecode
  return ⟨bytecode, elf, built.code.size, built.slots * 8⟩

end LeanCompiler
