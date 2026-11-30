import LeanSVM
open LeanSVM
namespace UserFixture

@[inline] def checkState (account : AccountView) (program : Ptr) : SolanaM Unit := do
  SolanaM.require (← pubkeyEq (AccountView.ownerPtr account) program) Err.incorrectProgramId
  SolanaM.require (!(← AccountView.isExecutable account)) Err.invalidAccountData
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 40) Err.accountDataTooSmall

-- Layout: authority pubkey (32 bytes), counter (u64), optional preserved suffix.
-- Ops: increment one counter; transfer between two; transfer then fail; raw-write probe.
def entrypoint (input : Ptr) : SolanaM Unit := do
  let (a, ix, program) ← Input.parse1 input
  SolanaM.require (ix.len == 9) Err.invalidInstructionData
  let op ← loadU8 ix.ptr
  let amount ← loadU64 ix.ptr 1
  SolanaM.require (op <= 3) Err.invalidInstructionData
  if op == 3 then
    -- Boundary control only: the native memory model does not enforce VM permissions.
    SolanaM.require ((← AccountView.dataLen a) >= 40) Err.accountDataTooSmall
    AccountView.writeDataU64 a 32 amount
  else
    checkState a program
    SolanaM.require (← AccountView.isSigner a) Err.missingRequiredSignature
    SolanaM.require (← pubkeyEq (AccountView.dataPtr a) (AccountView.keyPtr a)) Err.invalidArgument
    let balance ← AccountView.readDataU64 a 32
    if op == 0 then
      let next ← checkedAdd64 balance amount
      AccountView.writeDataU64 a 32 next
    else
      let (_, b, _, _) ← Input.parse2 input
      checkState b program
      let other ← AccountView.readDataU64 b 32
      let next ← checkedSub64 balance amount
      let received ← checkedAdd64 other amount
      AccountView.writeDataU64 a 32 next
      AccountView.writeDataU64 b 32 received
      SolanaM.require (op != 2) Err.invalidArgument
end UserFixture
