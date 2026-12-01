import Engine.Protocol
open Engine

private def assertThat (condition : Bool) (name : String) : IO Unit :=
  unless condition do throw (IO.userError s!"FAILED: {name}")

private def unwrap (x : Except String α) : IO α :=
  match x with | .ok a => pure a | .error e => throw (IO.userError e)

private def words (xs : List Nat) : ByteArray :=
  ByteArray.mk ((xs.flatMap (fun n : Nat => (encodeWord (Int.ofNat n) 8).toList)).toArray)

private def run (p : Array Instruction) (m : ByteArray := ByteArray.empty)
    (writable : Bool := true) (fuel : Nat := 100) : IO Execution := do
  unwrap (execute (← unwrap (assemble p)) m writable fuel 8)

private def rejected (x : Except String α) : Bool :=
  match x with | .error _ => true | .ok _ => false

private def exitInstruction : Instruction := ⟨.exit, 0, 0, 0, 0⟩

def main : IO UInt32 := do
  for value in [0, 1, 15, 1000, 4294967295, 18446744073709551614] do
    let input := words [value, 1]
    let result ← run Examples.counter input
    assertThat (result.outcome == .returned 0 && read64 (commit input result) 0 == (value+1).toUInt64) "counter"
  let overflow := words [18446744073709551615, 1]
  let r ← run Examples.counter overflow
  assertThat (r.outcome == .returned 1 && commit overflow r == overflow) "counter overflow"
  for amount in [0, 1, 9, 10, 11] do
    let input := words [10, 7, amount]
    let r ← run Examples.transfer input
    assertThat (r.outcome == .returned (if amount ≤ 10 then 0 else 1)) "transfer result"
    assertThat (commit input r == (if amount ≤ 10 then words [10-amount, 7+amount, amount] else input)) "transfer state"
  let input := words [10, 18446744073709551615, 1]
  let r ← run Examples.transfer input
  assertThat (r.outcome == .returned 1 && commit input r == input) "receiver overflow"
  let input := words [10, 1]
  let r ← run Examples.counter input false
  assertThat (r.outcome == .fault .writeAccess && r.state.memory == input && commit input r == input) "readonly"
  let partialWrite : Array Instruction := #[⟨.movImm, 2, 0, 0, 99⟩, ⟨.store64, 1, 2, 0, 0⟩,
    ⟨.load64, 0, 1, 16, 0⟩, exitInstruction]
  let input := words [7]
  let r ← run partialWrite input
  assertThat (r.outcome == .fault .readAccess && read64 r.state.memory 0 == 99 && commit input r == input) "partial write rollback"
  let r ← run #[⟨.movImm, 2, 0, 0, 99⟩, ⟨.store64, 1, 2, 0, 0⟩,
    ⟨.movImm, 0, 0, 0, 3⟩, exitInstruction] input
  assertThat (r.outcome == .returned 3 && read64 r.state.memory 0 == 99 && commit input r == input) "program failure rollback"
  let r ← run #[⟨.movImm, 0, 0, 0, -1⟩, ⟨.addImm, 0, 0, 0, 1⟩, exitInstruction]
  assertThat (r.outcome == .returned 0) "sign extension and wrapping add"
  let r ← run #[⟨.movImm, 0, 0, 0, 0⟩, ⟨.subImm, 0, 0, 0, 1⟩, exitInstruction]
  assertThat (r.outcome == .returned 18446744073709551615) "wrapping subtract"
  let r ← run #[⟨.jump, 0, 0, -1, 0⟩, exitInstruction] ByteArray.empty true 25
  assertThat (r.outcome == .fault .budget && r.state.steps == 25 && r.trace.size == 8) "bounded loop and trace"
  let r ← run #[exitInstruction] ByteArray.empty true 1
  assertThat (r.outcome == .returned 0 && r.state.steps == 1) "exact budget exit"
  for p in #[#[⟨.movImm, 10, 0, 0, 1⟩, exitInstruction],
    #[⟨.movReg, 0, 11, 0, 0⟩, exitInstruction], #[⟨.jump, 0, 0, 1, 0⟩, exitInstruction],
    #[⟨.jump, 0, 0, -2, 0⟩, exitInstruction], #[⟨.movImm, 0, 0, 0, 2147483648⟩, exitInstruction],
    #[⟨.movImm, 0, 0, 0, -2147483649⟩, exitInstruction], #[⟨.movImm, 0, 0, 0, 1⟩],
    #[⟨.exit, 1, 0, 0, 0⟩]] do
    assertThat (rejected (assemble p)) "invalid program rejected"
  for b in #[ByteArray.empty, ByteArray.mk #[0], ByteArray.mk #[0x85, 0, 0, 0, 0, 0, 0, 0]] do
    assertThat (rejected (decode b)) "unsupported or truncated bytecode rejected"
  for op in operations do
    let branch := op.branch
    let instruction : Instruction := match op with
      | .exit => exitInstruction
      | .jump => ⟨op, 0, 0, 0, 0⟩
      | .movImm | .addImm | .subImm => ⟨op, 0, 0, 0, -2147483648⟩
      | .eqImm => ⟨op, 0, 0, 0, -1⟩
      | .load64 | .store64 => ⟨op, 1, 2, -32768, 0⟩
      | _ => ⟨op, 0, 2, if branch then 0 else 0, 0⟩
    let program := #[instruction, exitInstruction]
    assertThat ((← unwrap (decode (← unwrap (assemble program)))) == program) "codec roundtrip"
  IO.println "engine tests passed: examples, arithmetic, typed faults, rollback, budgets, decoder and all 13 encodings"
  return 0
