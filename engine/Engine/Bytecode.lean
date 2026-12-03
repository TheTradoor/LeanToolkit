import Lean

/-! Original implementation of a deliberately small sBPF v3 instruction profile.
Encoding reference: solana-sbpf 0.23.0, src/ebpf.rs and src/program.rs.
This is a raw text-section decoder, not an ELF loader or a full SVM verifier. -/
namespace Engine
open Lean

inductive Op where
  | movImm | movReg | addImm | addReg | subImm | subReg
  | load8 | load16 | load32 | store8 | store16 | store32 | load64 | store64 | jump | eqImm | eqReg | ltReg | callImm | callReg | exit
  deriving BEq, DecidableEq, Repr, Inhabited

def Op.byte : Op → Nat
  | .movImm => 0xb7 | .movReg => 0xbf | .addImm => 0x07 | .addReg => 0x0f
  | .subImm => 0x17 | .subReg => 0x1f | .load64 => 0x79 | .store64 => 0x7b
  | .load8 => 0x71 | .load16 => 0x69 | .load32 => 0x61
  | .store8 => 0x73 | .store16 => 0x6b | .store32 => 0x63
  | .jump => 0x05 | .eqImm => 0x15 | .eqReg => 0x1d | .ltReg => 0xad
  | .callImm => 0x85 | .callReg => 0x8d | .exit => 0x95

def operations : List Op := [.movImm, .movReg, .addImm, .addReg, .subImm, .subReg,
  .load8, .load16, .load32, .store8, .store16, .store32, .load64, .store64, .jump, .eqImm, .eqReg, .ltReg, .callImm, .callReg, .exit]

def Op.label : Op → String
  | .movImm => "mov64_imm" | .movReg => "mov64_reg"
  | .addImm => "add64_imm" | .addReg => "add64_reg"
  | .subImm => "sub64_imm" | .subReg => "sub64_reg"
  | .load64 => "ldxdw" | .store64 => "stxdw"
  | .load8 => "ldxb" | .load16 => "ldxh" | .load32 => "ldxw"
  | .store8 => "stxb" | .store16 => "stxh" | .store32 => "stxw"
  | .jump => "ja" | .eqImm => "jeq_imm" | .eqReg => "jeq_reg"
  | .ltReg => "jlt_reg" | .callImm => "call_imm" | .callReg => "callx" | .exit => "exit"

instance : FromJson Op where
  fromJson? j := do
    let name ← j.getStr?
    match operations.find? (·.label == name) with
    | some op => return op
    | none => throw s!"unsupported opcode: {name}"

structure Instruction where
  op : Op
  dst : Nat := 0
  src : Nat := 0
  offset : Int := 0
  imm : Int := 0
  deriving BEq, Repr, FromJson, Inhabited

def signed (n bits : Nat) : Int :=
  if n < 2^(bits-1) then n else (n : Int) - (2^bits : Nat)

def word (b : ByteArray) (start count : Nat) : Nat :=
  (List.range count).foldl (fun n i => n + b[start+i]!.toNat * 2^(8*i)) 0

def decodeAt (b : ByteArray) (pc : Nat) : Except String Instruction := do
  let start := pc * 8
  unless start + 8 ≤ b.size do throw s!"truncated instruction start pc {pc}"
  let opcode := b[start]!.toNat
  let some op := operations.find? (·.byte == opcode)
    | throw s!"unsupported opcode {opcode} start pc {pc}"
  return ⟨op, b[start+1]!.toNat % 16, b[start+1]!.toNat / 16,
    signed (word b (start+2) 2) 16, signed (word b (start+4) 4) 32⟩

def Op.branch : Op → Bool
  | .jump | .eqImm | .eqReg | .ltReg => true
  | _ => false

def Op.writesRegister : Op → Bool
  | .movImm | .movReg | .addImm | .addReg | .subImm | .subReg | .load8 | .load16 | .load32 | .load64 => true
  | _ => false

def validate (xs : Array Instruction) : Except String Unit := do
  unless xs.size > 0 && xs.size ≤ 4096 do throw "program requires 1..4096 instructions"
  for pc in [:xs.size] do
    let i := xs[pc]!
    unless i.dst ≤ 10 && i.src ≤ 10 do throw s!"invalid register start pc {pc}"
    if i.op.writesRegister && i.dst == 10 then throw s!"r10 is read-only start pc {pc}"
    unless -32768 ≤ i.offset && i.offset ≤ 32767 &&
        -2147483648 ≤ i.imm && i.imm ≤ 2147483647 do throw s!"operand out of range start pc {pc}"
    let canonical : Bool := match i.op with
      | .movImm | .addImm | .subImm => i.src == 0 && i.offset == 0
      | .movReg | .addReg | .subReg => i.imm == 0 && i.offset == 0
      | .load8 | .load16 | .load32 | .store8 | .store16 | .store32 | .load64 | .store64 => i.imm == 0
      | .jump => i.dst == 0 && i.src == 0 && i.imm == 0
      | .eqImm => i.src == 0
      | .eqReg | .ltReg => i.imm == 0
      -- V3 src=1 identifies an internal PC-relative call. Syscalls (src=0)
      -- remain unsupported. V3 callx takes its register from the dst nibble.
      | .callImm => i.dst == 0 && i.src == 1 && i.offset == 0
      | .callReg => i.dst < 10 && i.src == 0 && i.offset == 0 && i.imm == 0
      | .exit => i.dst == 0 && i.src == 0 && i.offset == 0 && i.imm == 0
    unless canonical do throw s!"noncanonical operands start pc {pc}"
    if i.op.branch then
      let target := (pc : Int) + 1 + i.offset
      unless 0 ≤ target && target < xs.size do throw s!"branch outside program start pc {pc}"
    if i.op == .callImm then
      let target := (pc : Int) + 1 + i.imm
      unless 0 ≤ target && target < xs.size do throw s!"call outside program start pc {pc}"
  unless xs[xs.size-1]!.op == .exit do throw "program must end with exit"

def decode (b : ByteArray) : Except String (Array Instruction) := do
  unless b.size % 8 == 0 && b.size ≤ 32768 do throw "invalid bytecode length"
  let xs ← (List.range (b.size / 8)).toArray.mapM (decodeAt b)
  validate xs
  return xs

def encodeWord (n : Int) (size : Nat) : Array UInt8 :=
  let value := (n % (2^(8*size) : Nat)).toNat
  (List.range size).toArray.map (fun i => ((value / 2^(8*i)) % 256).toUInt8)

def assemble (xs : Array Instruction) : Except String ByteArray := do
  validate xs
  return ByteArray.mk (xs.foldl (fun bytes i => bytes ++
    #[i.op.byte.toUInt8, (i.dst + i.src * 16).toUInt8] ++
    encodeWord i.offset 2 ++ encodeWord i.imm 4) #[])
end Engine
