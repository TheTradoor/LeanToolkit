import Engine.Runtime
open Lean Elab Command

run_cmd do
  for name in #[``Engine.commit_fault, ``Engine.commit_nonzero, ``Engine.commit_success] do
    let axioms ← collectAxioms name
    let allowed := #[``propext, ``Quot.sound, ``Classical.choice]
    unless axioms.all (allowed.contains ·) do throwError "unexpected proof dependency: {name}: {axioms}"
    logInfo m!"ENGINE_COMMIT_PROOF={name} AXIOMS={axioms}"
