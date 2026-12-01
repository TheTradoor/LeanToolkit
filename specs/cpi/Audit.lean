import CpiSpec
import Comparison
open Lean Elab Command
run_cmd do
  let names : Array Name := #[``CpiSpec.failure_atomic, ``CpiSpec.success_conditions,
    ``CpiSpec.success_exact_and_bounded, ``CpiSpec.success_has_outer_authorization,
    ``CpiSpec.signer_cannot_escalate, ``CpiSpec.writable_cannot_escalate,
    ``CpiSpec.callee_rejection_atomic, ``CpiSpec.caller_rejection_atomic,
    ``CpiSpec.privilege_fault_precise, ``CpiSpec.privilege_is_not_program_error,
    ``CpiComparison.accepted_iff, ``CpiComparison.accepted_accounts]
  for name in names do
    match (← getEnv).find? name with
    | some (.thmInfo _) => pure ()
    | _ => throwError "missing CPI theorem: {name}"
    let axioms ← collectAxioms name
    unless (axioms.filter (!#[``propext, ``Quot.sound, ``Classical.choice].contains ·)).isEmpty do
      throwError "unapproved CPI proof dependencies: {name}: {axioms}"
    logInfo m!"CPI_PROOF={name}"
