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
end Engine.Examples
