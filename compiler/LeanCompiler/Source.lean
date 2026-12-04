import LeanCompiler.Codegen

namespace LeanCompiler.Source

private structure State where
  locals : Array UInt64
  memory : ByteArray
  writable : Bool
  remaining : Nat

private abbrev M := ExceptT Engine.Outcome (StateT State Id)

private def tick : M Unit := do
  let s ← get
  if s.remaining == 0 then throw (.fault .budget)
  set { s with remaining := s.remaining - 1 }

private def signed (value : UInt64) : Int :=
  if value.toNat < 9223372036854775808 then value.toNat
  else (value.toNat : Int) - 18446744073709551616

private def calculate (op : Binary) (a b : UInt64) : M UInt64 := do
  match op with
  | .add => return a + b
  | .sub => return a - b
  | .mul => return a * b
  | .div => if b == 0 then throw (.fault .divideByZero) else return a / b
  | .mod => if b == 0 then throw (.fault .divideByZero) else return a % b
  | .bitOr => return a ||| b
  | .bitAnd => return a &&& b
  | .bitXor => return a ^^^ b
  | .shl => return a <<< (b % 64)
  | .shr => return a >>> (b % 64)
  | .sar =>
    let quotient := signed a / (2 ^ (b.toNat % 64) : Nat)
    return (quotient % (18446744073709551616 : Int)).toNat.toUInt64

private def compare (op : Comparison) (a b : UInt64) : Bool :=
  match op with
  | .eq => a == b | .ne => a != b | .lt => a < b | .le => a ≤ b
  | .gt => a > b | .ge => a ≥ b | .slt => signed a < signed b
  | .sle => signed a ≤ signed b | .sgt => signed a > signed b
  | .sge => signed a ≥ signed b | .bits => (a &&& b) != 0

private def expression (e : Expr n) : M UInt64 := do
  tick
  match e with
  | .const value => return value
  | .var index => return (← get).locals[index.val]!
  | .binary op a b =>
    let left ← expression a
    let right ← expression b
    calculate op left right
  | .load64 offset =>
    let start := (← expression offset).toNat
    let memory := (← get).memory
    if start + 8 > memory.size then throw (.fault .readAccess)
    return ((List.range 8).foldl
      (fun total i => total + memory[start+i]!.toNat * 256^i) 0).toUInt64

private def statement (s : Stmt n) : M Unit := do
  tick
  match s with
  | .skip => pure ()
  | .assign index value =>
    let v ← expression value
    modify fun state => { state with locals := state.locals.set! index.val v }
  | .store64 offset value =>
    let start := (← expression offset).toNat
    let v := (← expression value).toNat
    let state ← get
    if start + 8 > state.memory.size || !state.writable then throw (.fault .writeAccess)
    let memory := (List.range 8).foldl
      (fun bytes i => bytes.set! (start+i) (v / 256^i % 256).toUInt8) state.memory
    set { state with memory := memory }
  | .seq a b => statement a; statement b
  | .ite c yes no =>
    let a ← expression c.left
    let b ← expression c.right
    if compare c.op a b then statement yes else statement no
  | .repeat count body =>
    for _ in [:count] do statement body
  | .ret code => throw (.returned (← expression code))

structure Result where
  outcome : Engine.Outcome
  staged : ByteArray
  committed : ByteArray

/-- Direct source evaluation has its own node budget, not an sBPF instruction count.
Compilation validates the supported syntax; evaluation does not execute generated code. -/
def interpret (program : Stmt n) (input : ByteArray) (writable := true)
    (budget := 100000) : Except String Result := do
  let _ ← compile program
  if input.size > 65536 || budget == 0 || budget > 100000 then
    throw "input or source budget exceeds bounds"
  let initial : State := ⟨Array.replicate n 0, input, writable, budget⟩
  let (result, state) := (statement program).run.run initial
  let outcome := match result with | .ok _ => .returned 0 | .error e => e
  let committed := match outcome with | .returned 0 => state.memory | _ => input
  return ⟨outcome, state.memory, committed⟩

end LeanCompiler.Source
