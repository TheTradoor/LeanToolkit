import LeanSVM

open LeanSVM

namespace UserFixture

/-- Execute ceiling mul-div independently of the built-in arithmetic dispatcher.
    Instruction: a:u64, b:u64, denominator:u64. Output: state[0..8]. -/
def entrypoint (input : Ptr) : SolanaM Unit := do
  let (account, ix, _) ← Input.parse1 input
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 8) Err.accountDataTooSmall
  SolanaM.require (ix.len == 24) Err.invalidInstructionData
  let a ← loadU64 ix.ptr
  let b ← loadU64 ix.ptr 8
  let denominator ← loadU64 ix.ptr 16
  let quotient ← Math.mulDiv64Ceil a b denominator
  storeU64 (AccountView.dataPtr account) 0 quotient

end UserFixture
