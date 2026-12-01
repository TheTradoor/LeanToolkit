import Lean

/-!
Executable verdict rules. Equality is structural and covers every field of the
typed observations, including all accounts in order. Nat arithmetic is unbounded;
there is no UInt64 overflow or truncated subtraction in compute-budget checks.
The input decoder, fixture expectations and runtime observations are boundaries,
not facts established by these proofs.
-/
namespace LeanToolkit

open Lean

structure Account where
  id : String
  address : List Nat
  owner : List Nat
  signer : Bool
  writable : Bool
  executable : Bool
  lamports : Nat
  data : List Nat
  deriving DecidableEq, FromJson

structure SingleState where
  code : Option Nat
  data : List Nat
  lamports : Nat
  deriving DecidableEq, FromJson

structure AccountState where
  code : Option Nat
  accounts : List Account
  deriving DecidableEq, FromJson

structure ReturnData where
  program_id : List Nat
  data : List Nat
  deriving DecidableEq, FromJson

structure Observation where
  code : Option Nat
  accounts : List Account
  runtime_error : Option String
  return_data : Option ReturnData
  deriving DecidableEq, FromJson

structure SingleCase where
  expected : SingleState
  model : SingleState
  runtime : SingleState
  owner_unchanged : Bool
  executable_unchanged : Bool
  runtime_error : Option String

structure AccountCase where
  expected : AccountState
  model : AccountState
  runtime : AccountState
  model_limitations : List String
  runtime_error : Option String

structure CpiCase where
  expected : Observation
  model : Observation
  runtime : Observation
  model_limitations : List String

structure MatrixCase where
  expected : AccountState
  model : AccountState
  reference : AccountState
  independent : AccountState
  model_limitations : List String
  reference_cu : Nat
  independent_cu : Nat
  require_cu_match : Bool

structure UpgradeCase where
  expected : Observation
  candidate_expected : Observation
  baseline : Observation
  candidate : Observation
  baseline_cu : Nat
  candidate_cu : Nat
  max_compute_increase : Nat
  max_compute_units : Nat

def require (reason : String) (p : Prop) [Decidable p] : List String :=
  if p then [] else [reason]

@[simp] theorem require_empty_iff (reason : String) (p : Prop) [Decidable p] :
    require reason p = [] ↔ p := by
  by_cases h : p <;> simp [require, h]

def agreement [DecidableEq α] (m r e : α) (ml rl : String) : List String :=
  require ml (m = e) ++ require rl (r = e) ++ require "model_vs_runtime" (m = r)

theorem agreement_empty_iff [DecidableEq α] (m r e : α) (ml rl : String) :
    agreement m r e ml rl = [] ↔ m = e ∧ r = e := by
  simp only [agreement, List.append_eq_nil_iff, require_empty_iff]
  constructor
  · intro h; exact h.1
  · rintro ⟨rfl, rfl⟩; exact ⟨⟨rfl, rfl⟩, rfl⟩

def mappedRuntime (code : Option Nat) (error : Option String) : Prop :=
  code ≠ none ∧ (code = some 0 → error = none)

instance (code : Option Nat) (error : Option String) : Decidable (mappedRuntime code error) :=
  inferInstanceAs (Decidable (_ ∧ _))

def singleReasons (external : Bool) (c : SingleCase) : List String :=
  agreement c.model c.runtime c.expected
    (if external then "model_vs_expected" else "model_vs_reference")
    (if external then "runtime_vs_expected" else "runtime_vs_reference") ++
  require (if external then "account_metadata_changed" else "unexpected_account_metadata")
    (c.owner_unchanged = true ∧ c.executable_unchanged = true) ++
  (if external then require "unexpected_runtime_error" (mappedRuntime c.runtime.code c.runtime_error) else [])

def accountReasons (c : AccountCase) : List String :=
  agreement c.model c.runtime c.expected "model_vs_expected" "runtime_vs_expected" ++
  require "unexpected_runtime_error" (mappedRuntime c.runtime.code c.runtime_error) ++
  require "model_contract_violation" (c.model_limitations = [])

def cpiReasons (c : CpiCase) : List String :=
  agreement c.model c.runtime c.expected "model_vs_expected" "runtime_vs_expected" ++
  require "model_contract_violation" (c.model_limitations = [])


def matrixReasons (c : MatrixCase) : List String :=
  require "native_model_vs_expected" (c.model = c.expected) ++
  require "litesvm_vs_expected" (c.reference = c.expected) ++
  require "leansol_vs_expected" (c.independent = c.expected) ++
  require "leansol_vs_litesvm" (c.independent = c.reference) ++
  require "native_model_contract_violation" (c.model_limitations = []) ++
  require "unmapped_runtime_fault" (c.reference.code ≠ none ∧ c.independent.code ≠ none) ++
  require "compute_units_differ" (c.require_cu_match = true → c.independent_cu = c.reference_cu)

def upgradeReasons (c : UpgradeCase) : List String :=
  require "baseline_vs_expected" (c.baseline = c.expected) ++
  require "candidate_vs_expected" (c.candidate = c.candidate_expected) ++
  require "compute_increase_budget_exceeded" (c.candidate_cu ≤ c.baseline_cu + c.max_compute_increase) ++
  require "compute_limit_exceeded" (c.candidate_cu ≤ c.max_compute_units)

def accepts (reasons : List String) : Bool := decide (reasons = [])

theorem cpi_correct (c : CpiCase) : accepts (cpiReasons c) = true ↔
    c.model = c.expected ∧ c.runtime = c.expected ∧ c.model_limitations = [] := by
  simp [accepts, cpiReasons, agreement_empty_iff, and_assoc]

def SingleContract (external : Bool) (c : SingleCase) : Prop :=
  c.model = c.expected ∧ c.runtime = c.expected ∧
  c.owner_unchanged = true ∧ c.executable_unchanged = true ∧
  (external = true → mappedRuntime c.runtime.code c.runtime_error)

def AccountContract (c : AccountCase) : Prop :=
  c.model = c.expected ∧ c.runtime = c.expected ∧
  mappedRuntime c.runtime.code c.runtime_error ∧ c.model_limitations = []

def MatrixContract (c : MatrixCase) : Prop :=
  c.model = c.expected ∧ c.reference = c.expected ∧ c.independent = c.expected ∧
  c.model_limitations = [] ∧ c.reference.code ≠ none ∧ c.independent.code ≠ none ∧
  (c.require_cu_match = true → c.independent_cu = c.reference_cu)

def UpgradeContract (c : UpgradeCase) : Prop :=
  c.baseline = c.expected ∧ c.candidate = c.candidate_expected ∧
  c.candidate_cu ≤ c.baseline_cu + c.max_compute_increase ∧
  c.candidate_cu ≤ c.max_compute_units

theorem single_correct (external : Bool) (c : SingleCase) :
    accepts (singleReasons external c) = true ↔ SingleContract external c := by
  cases external <;>
    simp [accepts, singleReasons, agreement_empty_iff, SingleContract, and_assoc]

theorem accounts_correct (c : AccountCase) :
    accepts (accountReasons c) = true ↔ AccountContract c := by
  simp [accepts, accountReasons, agreement_empty_iff, AccountContract, and_assoc]

theorem matrix_correct (c : MatrixCase) :
    accepts (matrixReasons c) = true ↔ MatrixContract c := by
  simp only [accepts, decide_eq_true_eq, matrixReasons, List.append_eq_nil_iff, require_empty_iff]
  constructor
  · intro h
    rcases h with ⟨⟨⟨⟨⟨⟨hm, hr⟩, hi⟩, _⟩, hl⟩, hf⟩, hc⟩
    exact ⟨hm, hr, hi, hl, hf.1, hf.2, hc⟩
  · rintro ⟨hm, hr, hi, hl, hf, hg, hc⟩
    exact ⟨⟨⟨⟨⟨⟨hm, hr⟩, hi⟩, hi.trans hr.symm⟩, hl⟩, ⟨hf, hg⟩⟩, hc⟩

theorem upgrade_correct (c : UpgradeCase) :
    accepts (upgradeReasons c) = true ↔ UpgradeContract c := by
  simp [accepts, upgradeReasons, UpgradeContract]

theorem shared_wrong_answer_rejected (c : AccountCase) (h : c.model ≠ c.expected) :
    accepts (accountReasons c) = false := by
  cases hx : accepts (accountReasons c) with
  | false => rfl
  | true => exact False.elim (h ((accounts_correct c).mp hx).1)

theorem every_runtime_account_matches (c : AccountCase)
    (h : accepts (accountReasons c) = true) :
    c.runtime.accounts = c.expected.accounts :=
  congrArg AccountState.accounts ((accounts_correct c).mp h).2.1

theorem model_gap_rejected (c : MatrixCase) (h : c.model_limitations ≠ []) :
    accepts (matrixReasons c) = false := by
  cases hx : accepts (matrixReasons c) with
  | false => rfl
  | true => exact False.elim (h ((matrix_correct c).mp hx).2.2.2.1)

theorem unmapped_fault_rejected (c : MatrixCase)
    (h : c.reference.code = none ∨ c.independent.code = none) :
    accepts (matrixReasons c) = false := by
  cases hx : accepts (matrixReasons c) with
  | false => rfl
  | true =>
    have hc := (matrix_correct c).mp hx
    exact False.elim (h.elim hc.2.2.2.2.1 hc.2.2.2.2.2.1)

theorem candidate_override_preserves_baseline (c : UpgradeCase)
    (h : accepts (upgradeReasons c) = true) : c.baseline = c.expected :=
  ((upgrade_correct c).mp h).1

theorem accepted_upgrade_within_budgets (c : UpgradeCase)
    (h : accepts (upgradeReasons c) = true) :
    c.candidate_cu ≤ c.baseline_cu + c.max_compute_increase ∧
    c.candidate_cu ≤ c.max_compute_units :=
  ((upgrade_correct c).mp h).2.2

theorem increase_matches_signed_delta (baseline candidate budget : Nat) :
    candidate ≤ baseline + budget ↔ (candidate : Int) - (baseline : Int) ≤ (budget : Int) := by
  omega

theorem lower_compute_within_increase (baseline candidate budget : Nat)
    (h : candidate ≤ baseline) : candidate ≤ baseline + budget := by
  omega

end LeanToolkit
