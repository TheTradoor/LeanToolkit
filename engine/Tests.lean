import Engine.ElfTests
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
  ElfTests.run
  let constants := words [18446744073709551615]
  for (ld, st, width) in [(Op.load8, Op.store8, 1), (.load16, .store16, 2),
      (.load32, .store32, 4), (.load64, .store64, 8)] do
    let code ← unwrap (assemble #[⟨ld, 2, 0, 0, 0⟩, ⟨st, 1, 2, 0, 0⟩, exitInstruction])
    let packed ← unwrap (Elf.packData code constants)
    let image ← unwrap (Elf.load packed)
    assertThat (image.rodata == constants && image.text == code) "data image round trip"
    let result ← unwrap (Elf.execute packed (words [0]) true 10)
    assertThat (result.outcome == .returned 0 && result.state.rodata == constants &&
      read64 result.state.memory 0 == (2^(8*width)-1 : Nat).toUInt64) "zero extend and truncate"
    let denied ← unwrap (assemble #[⟨st, 0, 0, 0, 0⟩, exitInstruction])
    let result ← unwrap (Elf.execute (← unwrap (Elf.packData denied constants)) (words [7]) true 10)
    assertThat (result.outcome == .fault .writeAccess && result.state.rodata == constants) "immutable constants"
  let code ← unwrap (assemble #[exitInstruction])
  for size in [0, 1, 7, 9, 65537] do
    assertThat (rejected (Elf.packData code (ByteArray.mk (Array.replicate size 0)))) "data pack size"
  assertThat (rejected (execute code ByteArray.empty true 1 0 0
    (ByteArray.mk (Array.replicate 65537 0)))) "runtime data cap"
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
      | .callImm => ⟨op, 0, 1, 0, 0⟩
      | .callReg => ⟨op, 2, 0, 0, 0⟩
      | .movImm | .addImm | .subImm => ⟨op, 0, 0, 0, -2147483648⟩
      | .mulImm | .orImm | .andImm | .xorImm => ⟨op, 0, 0, 0, -1⟩
      | .divImm | .modImm => ⟨op, 0, 0, 0, 1⟩
      | .lshImm | .rshImm | .arshImm => ⟨op, 0, 0, 0, 63⟩
      | .gtImm | .geImm | .setImm | .neImm | .sgtImm | .sgeImm | .ltImm | .leImm | .sltImm | .sleImm => ⟨op, 0, 0, 0, -1⟩
      | .eqImm => ⟨op, 0, 0, 0, -1⟩
      | .load64 | .store64 => ⟨op, 1, 2, -32768, 0⟩
      | _ => ⟨op, 0, 2, if branch then 0 else 0, 0⟩
    let program := #[instruction, exitInstruction]
    assertThat ((← unwrap (decode (← unwrap (assemble program)))) == program) "codec roundtrip"
  -- The nested example must preserve the entry's stack slot and saved pointer.
  let input := words [40, 2]
  let r ← run Examples.nestedCounter input
  assertThat (r.outcome == .returned 0 && commit input r == words [42, 2]) "nested counter"
  assertThat (r.state.frames.isEmpty && r.state.registers[6]! == inputBase &&
    r.state.registers[4]! == 40 && r.state.registers[10]! == initialRegisters[10]!) "nested restoration"
  assertThat (read64 r.state.stack 4088 == 40 && read64 r.state.stack 8184 == 40 &&
    read64 r.state.stack 12280 == 999) "three distinct stack slots"
  let input := words [18446744073709551615, 1]
  let r ← run Examples.nestedCounter input
  assertThat (r.outcome == .returned 1 && commit input r == input) "nested overflow rollback"
  let r ← run Examples.nestedCounter (words [40, 2]) false
  assertThat (r.outcome == .fault .writeAccess && read64 r.state.stack 12280 == 999)
    "stack stays writable with readonly input"
  -- Stack memory is private to a run, but not isolated between V3 frames.
  let stackAccess : Array Instruction := #[⟨.movImm, 2, 0, 0, 42⟩,
    ⟨.store64, 10, 2, -8, 0⟩, ⟨.load64, 0, 10, -8, 0⟩, exitInstruction]
  let r ← run stackAccess ByteArray.empty false
  assertThat (r.outcome == .returned 42) "stack access with readonly empty input"
  let r ← run #[⟨.load64, 0, 10, -8, 0⟩, exitInstruction]
  assertThat (r.outcome == .returned 0 && (stackWords r.state.stack).isEmpty) "fresh stack is zero"
  for offset in [-4096, -4089, -8, -1, 0, 4096] do
    let r ← run #[⟨.movImm, 2, 0, 0, 99⟩, ⟨.store64, 10, 2, offset, 0⟩,
      ⟨.load64, 0, 10, offset, 0⟩, exitInstruction]
    assertThat (r.outcome == .returned 99) "contiguous V3 stack and unaligned accesses"
  let r ← run #[⟨.load64, 0, 10, -4097, 0⟩, exitInstruction]
  assertThat (r.outcome == .fault .readAccess) "below stack"
  let r ← run #[⟨.movReg, 2, 10, 0, 0⟩, ⟨.addImm, 2, 0, 0, 258048⟩,
    ⟨.store64, 2, 0, -7, 0⟩, exitInstruction]
  assertThat (r.outcome == .fault .writeAccess && (stackWords r.state.stack).isEmpty)
    "cross-stack-boundary store has no partial write"
  -- A 64-frame configuration permits 63 nested calls; the next push faults.
  for calls in [0, 1, 2, 62, 63, 64] do
    let chain := ((List.range calls).toArray.flatMap (fun _ =>
      #[⟨.callImm, 0, 1, 0, 1⟩, exitInstruction])).push exitInstruction
    let r ← run chain ByteArray.empty true 1000
    assertThat (r.outcome == (if calls < 64 then .returned 0 else .fault .callDepth)) "call depth boundary"
    assertThat (r.state.frames.size == (if calls < 64 then 0 else 64)) "depth after return or fault"
  let recursive : Array Instruction := #[⟨.callImm, 0, 1, 0, -1⟩, exitInstruction]
  let r ← run recursive ByteArray.empty true 5
  assertThat (r.outcome == .fault .budget && r.state.frames.size == 5) "fuel inside recursion"
  let r ← run recursive ByteArray.empty true 100
  assertThat (r.outcome == .fault .callDepth && r.state.steps == 64) "recursive depth cap"
  -- Register calls consume the dst register, including r0 before any mutation.
  for lowBits in [0, 1, 7] do
    let r ← run #[⟨.load64, 0, 1, 0, 0⟩, ⟨.callReg, 0, 0, 0, 0⟩,
      exitInstruction, ⟨.movImm, 0, 0, 0, 7⟩, exitInstruction]
      (words [codeBase.toNat + 24 + lowBits])
    assertThat (r.outcome == .returned 7 && r.state.frames.isEmpty) "callx V3 address decoding"
  let r ← run #[⟨.callReg, 0, 0, 0, 0⟩, exitInstruction]
  assertThat (r.outcome == .fault .callTarget && r.state.frames.size == 1) "invalid dynamic call"
  -- A callee failure must roll back staged input changes at the session boundary.
  for failure in #[⟨.movImm, 0, 0, 0, 7⟩, ⟨.load64, 0, 10, -8193, 0⟩,
    ⟨.callImm, 0, 1, 0, -1⟩] do
    let p : Array Instruction := #[⟨.callImm, 0, 1, 0, 1⟩, exitInstruction,
      ⟨.movImm, 2, 0, 0, 99⟩, ⟨.store64, 1, 2, 0, 0⟩, failure, exitInstruction]
    let before := words [7]
    let r ← run p before
    assertThat (r.outcome != .returned 0 && read64 r.state.memory 0 == 99 && commit before r == before)
      "callee failure rollback"
  for call in #[⟨.callImm, 0, 0, 0, 0⟩, ⟨.callImm, 0, 2, 0, 0⟩,
    ⟨.callImm, 1, 1, 0, 0⟩, ⟨.callImm, 0, 1, 1, 0⟩,
    ⟨.callImm, 0, 1, 0, -2147483648⟩, ⟨.callImm, 0, 1, 0, 2147483647⟩,
    ⟨.callReg, 10, 0, 0, 0⟩, ⟨.callReg, 0, 1, 0, 0⟩,
    ⟨.callReg, 0, 0, 1, 0⟩, ⟨.callReg, 0, 0, 0, 1⟩] do
    assertThat (rejected (assemble #[call, exitInstruction])) "invalid call encoding"
    assertThat (rejected (assemble #[exitInstruction, call, exitInstruction])) "unreachable invalid call encoding"
  let before := words [7]
  let r ← run #[⟨.callImm, 0, 1, 0, 2⟩, ⟨.movImm, 0, 0, 0, 0⟩, exitInstruction,
    ⟨.movImm, 2, 0, 0, 99⟩, ⟨.store64, 1, 2, 0, 0⟩,
    ⟨.movImm, 0, 0, 0, 7⟩, exitInstruction] before
  assertThat (r.outcome == .returned 0 && commit before r == words [99]) "entry handles nonzero callee result"
  -- Integer semantics and consumer behavior are checked independently of the reference VM.
  for (op, value, rhs, expected) in [
      (Op.mulReg, 18446744073709551615, 2, 18446744073709551614),
      (.divReg, 18446744073709551615, 2, 9223372036854775807),
      (.modReg, 18446744073709551615, 2, 1),
      (.lshReg, 3, 65, 6), (.rshReg, 18446744073709551615, 64, 18446744073709551615),
      (.arshReg, 9223372036854775808, 63, 18446744073709551615),
      (.arshReg, 18446744073709551615, 1, 18446744073709551615)] do
    let r ← run #[⟨.load64, 0, 1, 0, 0⟩, ⟨.load64, 2, 1, 8, 0⟩,
      ⟨op, 0, 2, 0, 0⟩, exitInstruction] (words [value, rhs])
    assertThat (r.outcome == .returned expected.toUInt64) "integer boundary result"
  for op in [Op.divReg, .modReg] do
    let before := words [7]
    let r ← run #[⟨.movImm, 2, 0, 0, 99⟩, ⟨.store64, 1, 2, 0, 0⟩,
      ⟨op, 2, 0, 0, 0⟩, exitInstruction] before
    assertThat (r.outcome == .fault .divideByZero && read64 r.state.memory 0 == 99 &&
      commit before r == before) "arithmetic fault rolls back staged writes"
  let before := words [3, 999, 120, 3, 10, 999, 75, 2, 8, 999, 8, 5, 3, 999]
  let r ← run Examples.weightedBatch before true 1000
  assertThat (r.outcome == .returned 0 && commit before r ==
    words [3, 69, 120, 3, 10, 36, 75, 2, 8, 19, 8, 5, 3, 14]) "weighted records"
  let before := words [3, 999, 120, 3, 10, 999, 75, 2, 8, 999, 8, 5, 0, 999]
  let r ← run Examples.weightedBatch before true 1000
  assertThat (r.outcome == .returned 1 && read64 r.state.memory 40 == 36 &&
    read64 r.state.memory 72 == 19 && commit before r == before) "late record rollback"
  IO.println "engine tests passed: examples, arithmetic, faults, rollback, budgets, 58 encodings, stack and calls"
  return 0
