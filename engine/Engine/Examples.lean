import Engine.Runtime

/-! Consumers of the bytecode builder and runtime. Data words are sandbox
values, not token accounts, balances of SOL or deployed Solana programs. -/
namespace Engine.Examples
def counter : Array Instruction := #[
  ⟨.load64, 2, 1, 0, 0⟩, ⟨.load64, 3, 1, 8, 0⟩, ⟨.movReg, 4, 2, 0, 0⟩,
  ⟨.addReg, 2, 3, 0, 0⟩, ⟨.ltReg, 2, 4, 3, 0⟩, ⟨.store64, 1, 2, 0, 0⟩,
  ⟨.movImm, 0, 0, 0, 0⟩, ⟨.exit, 0, 0, 0, 0⟩,
  ⟨.movImm, 0, 0, 0, 1⟩, ⟨.exit, 0, 0, 0, 0⟩]

def transfer : Array Instruction := #[
  ⟨.load64, 2, 1, 0, 0⟩, ⟨.load64, 3, 1, 8, 0⟩, ⟨.load64, 4, 1, 16, 0⟩,
  ⟨.ltReg, 2, 4, 8, 0⟩, ⟨.movReg, 5, 3, 0, 0⟩, ⟨.addReg, 3, 4, 0, 0⟩,
  ⟨.ltReg, 3, 5, 5, 0⟩, ⟨.subReg, 2, 4, 0, 0⟩,
  ⟨.store64, 1, 2, 0, 0⟩, ⟨.store64, 1, 3, 8, 0⟩,
  ⟨.movImm, 0, 0, 0, 0⟩, ⟨.exit, 0, 0, 0, 0⟩,
  ⟨.movImm, 0, 0, 0, 1⟩, ⟨.exit, 0, 0, 0, 0⟩]

/-- Three functions: entry (0), checkedAdd (10), add (19). Each uses its own
stack slot; callees overwrite r6 while the caller's input pointer is preserved.
The external input layout and overflow policy are the same as `counter`. -/
def nestedCounter : Array Instruction := #[
  ⟨.load64, 2, 1, 0, 0⟩, ⟨.load64, 3, 1, 8, 0⟩, ⟨.movReg, 6, 1, 0, 0⟩,
  ⟨.store64, 10, 2, -8, 0⟩, ⟨.callImm, 0, 1, 0, 5⟩,
  ⟨.eqImm, 0, 0, 1, 0⟩, ⟨.exit, 0, 0, 0, 0⟩,
  ⟨.load64, 4, 10, -8, 0⟩, ⟨.store64, 6, 2, 0, 0⟩, ⟨.exit, 0, 0, 0, 0⟩,
  -- checkedAdd
  ⟨.movReg, 6, 2, 0, 0⟩, ⟨.store64, 10, 6, -8, 0⟩,
  ⟨.callImm, 0, 1, 0, 6⟩, ⟨.load64, 6, 10, -8, 0⟩,
  ⟨.ltReg, 2, 6, 2, 0⟩, ⟨.movImm, 0, 0, 0, 0⟩, ⟨.exit, 0, 0, 0, 0⟩,
  ⟨.movImm, 0, 0, 0, 1⟩, ⟨.exit, 0, 0, 0, 0⟩,
  -- add
  ⟨.movImm, 6, 0, 0, 999⟩, ⟨.store64, 10, 6, -8, 0⟩,
  ⟨.addReg, 2, 3, 0, 0⟩, ⟨.exit, 0, 0, 0, 0⟩]
/-- Up to 16 weighted records. Each result is ceil(value * multiplier / divisor).
The program rejects zero divisors and product/total overflow before committing.
Layout: count, total, then 32-byte records (value, multiplier, divisor, output).
All fields are unsigned little-endian 64-bit words. -/
def weightedBatch : Array Instruction := #[
  ⟨.load64, 2, 1, 0, 0⟩,
  ⟨.gtImm, 2, 0, 29, 16⟩,
  ⟨.movReg, 6, 1, 0, 0⟩,
  ⟨.addImm, 6, 0, 0, 16⟩,
  ⟨.movImm, 7, 0, 0, 0⟩,
  ⟨.movImm, 8, 0, 0, 0⟩,
  ⟨.geReg, 7, 2, 21, 0⟩,
  ⟨.load64, 3, 6, 0, 0⟩,
  ⟨.load64, 4, 6, 8, 0⟩,
  ⟨.load64, 5, 6, 16, 0⟩,
  ⟨.eqImm, 5, 0, 20, 0⟩,
  ⟨.eqImm, 3, 0, 3, 0⟩,
  ⟨.movImm, 9, 0, 0, -1⟩,
  ⟨.divReg, 9, 3, 0, 0⟩,
  ⟨.gtReg, 4, 9, 16, 0⟩,
  ⟨.mulReg, 3, 4, 0, 0⟩,
  ⟨.movReg, 9, 3, 0, 0⟩,
  ⟨.modReg, 9, 5, 0, 0⟩,
  ⟨.divReg, 3, 5, 0, 0⟩,
  ⟨.eqImm, 9, 0, 1, 0⟩,
  ⟨.addImm, 3, 0, 0, 1⟩,
  ⟨.movReg, 9, 8, 0, 0⟩,
  ⟨.addReg, 8, 3, 0, 0⟩,
  ⟨.ltReg, 8, 9, 7, 0⟩,
  ⟨.store64, 6, 3, 24, 0⟩,
  ⟨.addImm, 6, 0, 0, 32⟩,
  ⟨.addImm, 7, 0, 0, 1⟩,
  ⟨.jump, 0, 0, -22, 0⟩,
  ⟨.store64, 1, 8, 8, 0⟩,
  ⟨.movImm, 0, 0, 0, 0⟩,
  ⟨.exit, 0, 0, 0, 0⟩,
  ⟨.movImm, 0, 0, 0, 1⟩,
  ⟨.exit, 0, 0, 0, 0⟩]
end Engine.Examples
