import Lean

namespace CpiSpec

def maxU64 : Nat := 18446744073709551615

structure State where
  caller : Nat
  callee : Nat
  deriving Repr, DecidableEq

/-- Projection of two distinct data accounts and one loaded callee, with no seeds or nesting. -/
structure Input where
  before : State
  amount : Nat
  op : Nat
  instructionValid : Bool
  callerOwner : Bool
  callerWritable : Bool
  callerSize : Nat
  calleeIdentity : Bool
  calleeOwner : Bool
  calleeWritable : Bool
  calleeSize : Nat
  signer : Bool
  authority : Bool
  deriving Repr

inductive Outcome where
  | success
  | programError (code : Nat)
  | privilegeEscalation
  deriving Repr, DecidableEq

def innerSigner (i : Input) : Bool := i.op == 4 || i.signer
def innerWritable (i : Input) : Bool := i.op != 6 && (i.op == 5 || i.calleeWritable)
def escalates (i : Input) : Bool :=
  (innerSigner i && !i.signer) || (innerWritable i && !i.calleeWritable)

/-- Ordered checks before the caller's first write and CPI dispatch. -/
def outerError (i : Input) : Option Nat :=
  if !i.instructionValid || i.op > 7 then some 3
  else if !i.callerOwner then some 7
  else if !i.callerWritable then some 4
  else if i.callerSize < 40 then some 5
  else if !i.calleeIdentity then some 7
  else if i.before.caller + 1 > maxU64 then some 24
  else none

/-- Runtime privilege rejection is separate from the callee's returned program errors. -/
def outcome (i : Input) : Outcome :=
  match outerError i with
  | some code => .programError code
  | none =>
    if escalates i then .privilegeEscalation
    else if !i.calleeOwner then .programError 7
    else if !innerWritable i then .programError 4
    else if i.calleeSize < 40 then .programError 5
    else if !innerSigner i then .programError 8
    else if !i.authority then .programError 2
    else if i.op == 1 then .programError 2
    else if i.before.callee + i.amount > maxU64 then .programError 24
    else if i.op == 2 then .programError 2
    else if i.op == 3 then .programError 2
    else if i.before.caller + 2 > maxU64 then .programError 24
    else .success

/-- Transaction boundary: no partial caller/callee writes survive an error. -/
def committed (i : Input) : State :=
  if outcome i = .success then ⟨i.before.caller + 2, i.before.callee + i.amount⟩
  else i.before

theorem failure_atomic (i : Input) (h : outcome i ≠ .success) :
    committed i = i.before := by simp [committed, h]

set_option maxHeartbeats 2000000 in
theorem success_conditions (i : Input) (h : outcome i = .success) :
    outerError i = none ∧ escalates i = false ∧ i.calleeOwner = true ∧
    innerWritable i = true ∧ innerSigner i = true ∧ i.authority = true ∧
    i.op ≠ 1 ∧ i.op ≠ 2 ∧ i.op ≠ 3 ∧
    i.before.caller + 2 ≤ maxU64 ∧ i.before.callee + i.amount ≤ maxU64 := by
  unfold outcome at h
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all
  split at h <;> simp_all

theorem success_exact_and_bounded (i : Input) (h : outcome i = .success) :
    (committed i).caller = i.before.caller + 2 ∧
    (committed i).callee = i.before.callee + i.amount ∧
    (committed i).caller ≤ maxU64 ∧ (committed i).callee ≤ maxU64 := by
  have facts := success_conditions i h
  simp_all [committed]

theorem success_has_outer_authorization (i : Input) (h : outcome i = .success) :
    i.callerOwner = true ∧ i.callerWritable = true ∧ i.calleeIdentity = true := by
  have ho := (success_conditions i h).1
  unfold outerError at ho
  split at ho <;> simp_all
  split at ho <;> simp_all
  split at ho <;> simp_all
  split at ho <;> simp_all
  split at ho <;> simp_all

theorem signer_cannot_escalate (i : Input) (h : innerSigner i = true)
    (missing : i.signer = false) : outcome i ≠ .success ∧ committed i = i.before := by
  have fail : outcome i ≠ .success := by
    intro ok
    have safe := (success_conditions i ok).2.1
    simp [escalates, h, missing] at safe
  exact ⟨fail, failure_atomic i fail⟩

theorem writable_cannot_escalate (i : Input) (h : innerWritable i = true)
    (missing : i.calleeWritable = false) : outcome i ≠ .success ∧ committed i = i.before := by
  have fail : outcome i ≠ .success := by
    intro ok
    have safe := (success_conditions i ok).2.1
    simp [escalates, h, missing] at safe
  exact ⟨fail, failure_atomic i fail⟩

theorem callee_rejection_atomic (i : Input) (h : i.op = 1 ∨ i.op = 2) :
    outcome i ≠ .success ∧ committed i = i.before := by
  have fail : outcome i ≠ .success := by
    intro ok
    have facts := success_conditions i ok
    rcases h with h | h <;> simp_all
  exact ⟨fail, failure_atomic i fail⟩

theorem caller_rejection_atomic (i : Input) (h : i.op = 3) :
    outcome i ≠ .success ∧ committed i = i.before := by
  have fail : outcome i ≠ .success := by
    intro ok
    have facts := success_conditions i ok
    simp_all
  exact ⟨fail, failure_atomic i fail⟩

theorem privilege_fault_precise (i : Input) (ready : outerError i = none)
    (fault : escalates i = true) : outcome i = .privilegeEscalation ∧ committed i = i.before := by
  have h : outcome i = .privilegeEscalation := by simp [outcome, ready, fault]
  exact ⟨h, failure_atomic i (by simp [h])⟩

theorem privilege_is_not_program_error (code : Nat) :
    Outcome.privilegeEscalation ≠ Outcome.programError code := by simp

end CpiSpec
