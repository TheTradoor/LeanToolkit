import Engine.Runtime

/-! Two consumers of the bytecode builder and runtime. Data words are sandbox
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
end Engine.Examples
