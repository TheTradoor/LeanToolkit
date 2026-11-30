import LeanSVM

open LeanSVM

namespace Conformance

/-- A fixed-size input makes zero-length and partial-prefix comparisons explicit.
    Wire format: length:u64, left:[u8;64], right:[u8;64].
    The result occupies data[4..8]; surrounding bytes must be preserved. -/
def memcmpEntry (input : Ptr) : SolanaM Unit := do
  let (account, ix, _) ← Input.parse1 input
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 16) Err.accountDataTooSmall
  SolanaM.require (ix.len == 136) Err.invalidInstructionData
  let length ← loadU64 ix.ptr
  SolanaM.require (length <= 64) Err.invalidInstructionData
  sysMemcmp (ix.ptr + 8) (ix.ptr + 72) length (AccountView.dataPtr account + 4)

/-- Exercise the same arithmetic functions used by the example programs.
    Wire format: operation:u8, a:u64, b:u64, denominator:u64.
    Operations: checked add/subtract, floor mul-div, integer square root.
    Opcode 3 is reserved: the ceiling helper is a separate compilation probe. -/
def arithmeticEntry (input : Ptr) : SolanaM Unit := do
  let (account, ix, _) ← Input.parse1 input
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 16) Err.accountDataTooSmall
  SolanaM.require (ix.len == 25) Err.invalidInstructionData
  let op ← loadU8 ix.ptr
  let a ← loadU64 ix.ptr 1
  let b ← loadU64 ix.ptr 9
  let d ← loadU64 ix.ptr 17
  if op == 0 then
    let result ← checkedAdd64 a b
    storeU64 (AccountView.dataPtr account) 4 result
  else if op == 1 then
    let result ← checkedSub64 a b Err.arithmeticOverflow
    storeU64 (AccountView.dataPtr account) 4 result
  else if op == 2 then
    let result ← LeanSVM.Math.mulDiv64 a b d
    storeU64 (AccountView.dataPtr account) 4 result
  else if op == 4 then
    storeU64 (AccountView.dataPtr account) 4 (LeanSVM.Math.isqrt64 a)
  else
    SolanaM.fail Err.invalidInstructionData

/-- Keep the ceiling helper's compiler compatibility visible independently of the
    supported arithmetic suite. Compilation is probed and its outcome reported. -/
def ceilingProbe (input : Ptr) : SolanaM Unit := do
  let (account, ix, _) ← Input.parse1 input
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 16) Err.accountDataTooSmall
  SolanaM.require (ix.len == 25) Err.invalidInstructionData
  let a ← loadU64 ix.ptr 1
  let b ← loadU64 ix.ptr 9
  let d ← loadU64 ix.ptr 17
  let result ← LeanSVM.Math.mulDiv64Ceil a b d
  storeU64 (AccountView.dataPtr account) 4 result

end Conformance
