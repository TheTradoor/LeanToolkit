import Lean

namespace CpiComparison
open Lean

/-- Complete, ordered data-account observation; decoding is a trust boundary. -/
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

structure Case where
  expected : Observation
  model : Observation
  runtime : Observation
  deriving FromJson

def accepts (c : Case) : Bool := decide (c.model = c.expected ∧ c.runtime = c.expected)

theorem accepted_iff (c : Case) : accepts c = true ↔
    c.model = c.expected ∧ c.runtime = c.expected := by simp [accepts]

theorem accepted_accounts (c : Case) (h : accepts c = true) :
    c.runtime.accounts = c.expected.accounts ∧ c.model.accounts = c.expected.accounts := by
  have facts := (accepted_iff c).mp h
  exact ⟨congrArg Observation.accounts facts.2, congrArg Observation.accounts facts.1⟩

end CpiComparison
