import LeanSVM

open LeanSVM

namespace UserFixture

/-- Add an unsigned amount without exceeding an account's configured cap.
    Instruction: amount:u64. State: balance:u64, cap:u64, optional trailing bytes. -/
def entrypoint (input : Ptr) : SolanaM Unit := do
  let (account, ix, _) ← Input.parse1 input
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 16) Err.accountDataTooSmall
  SolanaM.require (ix.len == 8) Err.invalidInstructionData
  let balance ← loadU64 (AccountView.dataPtr account)
  let cap ← loadU64 (AccountView.dataPtr account) 8
  let amount ← loadU64 ix.ptr
  let next ← checkedAdd64 balance amount
  SolanaM.require (next <= cap) Err.invalidArgument
  storeU64 (AccountView.dataPtr account) 0 next

end UserFixture
