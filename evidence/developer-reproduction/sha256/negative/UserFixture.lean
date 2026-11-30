import LeanSVM

open LeanSVM

namespace UserFixture

-- Instruction: count:u8, three (offset:u8, length:u8) pairs, payload bytes.
-- Offsets refer to the payload. Descriptors are constructed on the stack.
@[inline] def writeSlice (ixPtr payloadLen descPtr slot : UInt64) : SolanaM Unit := do
  let offset := (← loadU8 ixPtr (1 + slot * 2)).toUInt64
  let len := (← loadU8 ixPtr (2 + slot * 2)).toUInt64
  SolanaM.require (offset <= payloadLen && len <= payloadLen - offset) Err.invalidInstructionData
  storeU64 descPtr (slot * 16) (ixPtr + 7 + offset)
  storeU64 descPtr (slot * 16 + 8) len

def entrypoint (input : Ptr) : SolanaM Unit := do
  let (account, ix, _) ← Input.parse1 input
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 40) Err.accountDataTooSmall
  SolanaM.require (ix.len >= 7) Err.invalidInstructionData
  let count := (← loadU8 ix.ptr).toUInt64
  SolanaM.require (count <= 3) Err.invalidInstructionData
  let descriptors ← stackAlloc 48
  if count > 0 then writeSlice ix.ptr (ix.len - 7) descriptors 0
  if count > 1 then writeSlice ix.ptr (ix.len - 7) descriptors 1
  if count > 2 then writeSlice ix.ptr (ix.len - 7) descriptors 2
  let result ← sha256 descriptors count (AccountView.dataPtr account + 4)
  SolanaM.require (result == 0) Err.invalidArgument

end UserFixture
