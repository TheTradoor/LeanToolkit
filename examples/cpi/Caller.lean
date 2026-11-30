import LeanSVM
open LeanSVM
namespace Caller

def entrypoint (input : Ptr) : SolanaM Unit := do
  let (state, target, callee, ix, program) ← Input.parse3 input
  SolanaM.require (ix.len == 9) Err.invalidInstructionData
  let op ← loadU8 ix.ptr
  SolanaM.require (op <= 7) Err.invalidInstructionData
  SolanaM.require (← pubkeyEq (AccountView.ownerPtr state) program) Err.incorrectProgramId
  SolanaM.require (← AccountView.isWritable state) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen state) >= 40) Err.accountDataTooSmall
  let key := AccountView.keyPtr callee
  let word : UInt64 := 0x0a0a0a0a0a0a0a0a
  SolanaM.require ((← loadU64 key 0) == word && (← loadU64 key 8) == word &&
    (← loadU64 key 16) == word && (← loadU64 key 24) == word) Err.incorrectProgramId
  SolanaM.require (← AccountView.isExecutable callee) Err.incorrectProgramId
  let count ← AccountView.readDataU64 state 32
  let attempted ← checkedAdd64 count 1
  AccountView.writeDataU64 state 32 attempted
  let buf ← stackAlloc 184
  let metas := buf + 40
  let infos := buf + 72
  let outerWritable ← AccountView.isWritable target
  let outerSigner ← AccountView.isSigner state
  let writable : UInt8 := if op == 6 then 0 else if op == 5 then 1 else if outerWritable then 1 else 0
  let signer : UInt8 := if op == 4 then 1 else if outerSigner then 1 else 0
  CPI.writeMeta metas target writable 0
  CPI.writeMeta (metas + 16) state 0 signer
  CPI.writeAccountInfo infos target
  CPI.writeAccountInfo (infos + 56) state
  CPI.writeInstruction buf key metas 2 ix.ptr ix.len
  let rc ← sysInvokeSignedC buf infos 2 0 0
  SolanaM.require (rc == 0) rc
  SolanaM.require (op != 3) Err.invalidArgument
  let completed ← checkedAdd64 attempted 1
  AccountView.writeDataU64 state 32 completed
end Caller
