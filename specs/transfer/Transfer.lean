import Lean
namespace Transfer
def maxU64 : Nat := 18446744073709551615
structure Input where
  sender : Nat
  receiver : Nat
  amount : Nat
  signer : Bool
  authority : Bool
  rollback : Bool
  deriving Repr
structure Result where
  code : Nat
  sender : Nat
  receiver : Nat
  deriving Repr
def fail (i : Input) (code : Nat) : Result := ⟨code, i.sender, i.receiver⟩
/-- Precondition: two distinct writable, program-owned data accounts with valid layout.
Balances are data fields, not lamports. Error priority matches the example. -/
def run (i : Input) : Result :=
  if i.signer = false then fail i 8
  else if i.authority = false then fail i 2
  else if i.sender > maxU64 ∨ i.receiver > maxU64 ∨ i.amount > maxU64 then fail i 24
  else if i.amount > i.sender ∨ i.receiver + i.amount > maxU64 then fail i 24
  else if i.rollback = true then fail i 2
  else ⟨0, i.sender - i.amount, i.receiver + i.amount⟩
theorem conserves_total (i : Input) :
    (run i).sender + (run i).receiver = i.sender + i.receiver := by
  unfold run
  split <;> simp_all [fail]
  split <;> simp_all
  split <;> simp_all
  split <;> simp_all
  split <;> simp_all
  omega
theorem failure_preserves_balances (i : Input) (h : (run i).code ≠ 0) :
    (run i).sender = i.sender ∧ (run i).receiver = i.receiver := by
  by_cases h1 : i.signer = false <;>
    by_cases h2 : i.authority = false <;>
    by_cases h3 : i.sender > maxU64 ∨ i.receiver > maxU64 ∨ i.amount > maxU64 <;>
    by_cases h4 : i.amount > i.sender ∨ i.receiver + i.amount > maxU64 <;>
    by_cases h5 : i.rollback = true <;>
    simp [run, fail, h1, h2, h3, h4, h5] at h ⊢ <;> omega
theorem missing_signature_rejected (i : Input) (h : i.signer = false) :
    (run i).code = 8 ∧ (run i).sender = i.sender ∧ (run i).receiver = i.receiver := by
  simp [run, h, fail]
theorem wrong_authority_rejected (i : Input) (h : i.signer = true)
    (a : i.authority = false) : (run i).code = 2 := by
  simp [run, h, a, fail]
theorem success_exact_and_bounded (i : Input) (h : (run i).code = 0) :
    (run i).sender = i.sender - i.amount ∧
    (run i).receiver = i.receiver + i.amount ∧
    (run i).sender ≤ maxU64 ∧ (run i).receiver ≤ maxU64 := by
  by_cases h1 : i.signer = false <;>
    by_cases h2 : i.authority = false <;>
    by_cases h3 : i.sender > maxU64 ∨ i.receiver > maxU64 ∨ i.amount > maxU64 <;>
    by_cases h4 : i.amount > i.sender ∨ i.receiver + i.amount > maxU64 <;>
    by_cases h5 : i.rollback = true <;>
    simp [run, fail, h1, h2, h3, h4, h5] at h ⊢ <;> omega
theorem forced_rollback_preserves_balances (i : Input) (h : i.rollback = true) :
    (run i).sender = i.sender ∧ (run i).receiver = i.receiver := by
  unfold run
  split <;> simp_all [fail]
  split <;> simp_all
  split <;> simp_all
  split <;> simp_all
end Transfer
