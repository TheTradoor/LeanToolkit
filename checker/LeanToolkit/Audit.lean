import LeanToolkit.Core

open Lean Elab Command

/- Reject unfinished proofs, native-decide trust, and project-specific axioms. -/
run_cmd do
  let names : Array Name := #[
    ``LeanToolkit.single_correct, ``LeanToolkit.accounts_correct, ``LeanToolkit.cpi_correct,
    ``LeanToolkit.matrix_correct, ``LeanToolkit.upgrade_correct,
    ``LeanToolkit.shared_wrong_answer_rejected, ``LeanToolkit.every_runtime_account_matches,
    ``LeanToolkit.model_gap_rejected, ``LeanToolkit.unmapped_fault_rejected,
    ``LeanToolkit.candidate_override_preserves_baseline,
    ``LeanToolkit.accepted_upgrade_within_budgets,
    ``LeanToolkit.increase_matches_signed_delta, ``LeanToolkit.lower_compute_within_increase]
  let allowed := #[``propext, ``Quot.sound, ``Classical.choice]
  for name in names do
    match (← getEnv).find? name with
    | some (.thmInfo _) => pure ()
    | _ => throwError "missing checker theorem: {name}"
    let axioms ← collectAxioms name
    let extra := axioms.filter (!allowed.contains ·)
    unless extra.isEmpty do
      throwError "unapproved checker proof dependencies: {name}: {extra}"
    logInfo m!"CHECKER_PROOF_JSON={Json.compress (Json.mkObj [
      ("theorem", toJson name.toString), ("axioms", toJson (axioms.map Name.toString))])}"
