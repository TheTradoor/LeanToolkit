import Transfer
open Lean Elab Command
run_cmd do
  let names : Array Name := #[``Transfer.conserves_total,
    ``Transfer.failure_preserves_balances, ``Transfer.missing_signature_rejected,
    ``Transfer.wrong_authority_rejected, ``Transfer.success_exact_and_bounded,
    ``Transfer.forced_rollback_preserves_balances]
  for name in names do
    match (← getEnv).find? name with
    | some (.thmInfo _) => pure ()
    | _ => throwError "missing transfer theorem: {name}"
    let axioms ← collectAxioms name
    unless (axioms.filter (!#[``propext, ``Quot.sound, ``Classical.choice].contains ·)).isEmpty do
      throwError "unapproved transfer proof dependencies: {name}: {axioms}"
    logInfo m!"TRANSFER_PROOF={name}"
