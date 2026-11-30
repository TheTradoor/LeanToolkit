import LeanSVM

open LeanSVM

namespace UserFixture

@[noinline] def unitLeaf (value : UInt64) : SolanaM Unit := do
  SolanaM.require (value != 0) Err.invalidArgument
  SolanaM.require (value != 1) Err.invalidAccountData

@[noinline] def unitMiddle (value : UInt64) : SolanaM Unit :=
  unitLeaf value

@[noinline] def unitOuter (value : UInt64) : SolanaM Unit :=
  unitMiddle value

@[noinline] def scalarLeaf (value : UInt64) : SolanaM UInt64 := do
  SolanaM.require (value != 0) Err.invalidArgument
  SolanaM.require (value != 1) Err.invalidAccountData
  return value + 7

@[noinline] def scalarMiddle (value : UInt64) : SolanaM UInt64 :=
  scalarLeaf value

@[noinline] def scalarOuter (value : UInt64) : SolanaM UInt64 :=
  scalarMiddle value

/-- Exercise outlined Unit and scalar wrappers, including writes before failure.
    Instruction: operation:u8, first:u64, second:u64. State: result:u64, marker:u64. -/
def entrypoint (input : Ptr) : SolanaM Unit := do
  let (account, ix, _) ← Input.parse1 input
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 16) Err.accountDataTooSmall
  SolanaM.require (ix.len == 17) Err.invalidInstructionData
  let operation ← loadU8 ix.ptr
  let first ← loadU64 ix.ptr 1
  let second ← loadU64 ix.ptr 9
  let state := AccountView.dataPtr account
  storeU64 state 0 99
  let result ← if operation == 0 then do
      unitOuter first
      pure 17
    else if operation == 1 then
      scalarOuter first
    else if operation == 2 then do
      let value ← scalarOuter first
      unitOuter second
      pure value
    else
      SolanaM.fail Err.invalidInstructionData
  storeU64 state 0 result
  storeU64 state 8 48879

end UserFixture
