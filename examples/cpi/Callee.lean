import LeanSVM
open LeanSVM
namespace Callee

def entrypoint (input : Ptr) : SolanaM Unit := do
  let (state, authority, ix, program) ← Input.parse2 input
  SolanaM.require (ix.len == 9) Err.invalidInstructionData
  let op ← loadU8 ix.ptr
  SolanaM.require (op <= 7) Err.invalidInstructionData
  SolanaM.require (← pubkeyEq (AccountView.ownerPtr state) program) Err.incorrectProgramId
  SolanaM.require (← AccountView.isWritable state) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen state) >= 40) Err.accountDataTooSmall
  SolanaM.require (← AccountView.isSigner authority) Err.missingRequiredSignature
  SolanaM.require (← pubkeyEq (AccountView.dataPtr state) (AccountView.keyPtr authority)) Err.invalidArgument
  SolanaM.require (op != 1) Err.invalidArgument
  let count ← AccountView.readDataU64 state 32
  let amount ← loadU64 ix.ptr 1
  let next ← checkedAdd64 count amount
  AccountView.writeDataU64 state 32 next
  SolanaM.require (op != 2) Err.invalidArgument
end Callee
