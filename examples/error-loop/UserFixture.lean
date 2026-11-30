import LeanSVM

open LeanSVM

namespace UserFixture

/-- A bounded recursive helper with an error at a selected countdown position. -/
def scanLoop (remaining stop total : UInt64) : SolanaM UInt64 := do
  if h : remaining = 0 then
    return total
  else
    SolanaM.require (remaining != stop) Err.invalidArgument
    scanLoop (remaining - 1) stop (total + 1)
termination_by remaining.toNat
decreasing_by
  have h1 : (1 : UInt64).toNat = 1 := rfl
  have hpos : 0 < remaining.toNat := by
    have hne : remaining.toNat ≠ 0 := fun hz => h (UInt64.toNat_inj.mp (by rw [hz]; rfl))
    omega
  change (remaining - 1).toNat < remaining.toNat
  rw [UInt64.toNat_sub_of_le, h1]
  · omega
  · exact UInt64.le_iff_toNat_le.mpr (by rw [h1]; omega)

/-- Consume the loop result before a visible continuation write.
    Instruction: count:u64, stop:u64. State: result:u64, marker:u64. -/
def entrypoint (input : Ptr) : SolanaM Unit := do
  let (account, ix, _) ← Input.parse1 input
  SolanaM.require (← AccountView.isWritable account) Err.invalidAccountData
  SolanaM.require ((← AccountView.dataLen account) >= 16) Err.accountDataTooSmall
  SolanaM.require (ix.len == 16) Err.invalidInstructionData
  let count ← loadU64 ix.ptr
  let stop ← loadU64 ix.ptr 8
  SolanaM.require (count <= 8) Err.invalidArgument
  let state := AccountView.dataPtr account
  storeU64 state 0 99
  let result ← scanLoop count stop 0
  storeU64 state 0 result
  storeU64 state 8 48879

end UserFixture
