import Lean
import Examples

open Lean Elab Command

run_cmd do
  let env ← getEnv
  let required : Array Name := #[
    ``LeanSVM.SvmState.readU64_writeU64_same,
    ``LeanSVM.Math.mulDiv64_div_zero,
    ``LeanSVM.Math.mulDiv64_fast_exact,
    ``Examples.Counter.counter_increment_adds_one,
    ``Examples.Counter.counter_increment_overflow_rejected,
    ``Examples.Vault.vault_transfer_conserves_lamports,
    ``Examples.Vault.vault_rejects_insufficient_funds]
  let optional : Array Name := #[`LeanSVM.sysMemcmp_zero_length, `LeanSVM.sysMemcmp_self]
  let allowed : Array Name := #[``propext, ``Quot.sound, ``Classical.choice]
  for name in required ++ optional do
    match env.find? name with
    | none =>
      if required.contains name then throwError "missing theorem {name}"
    | some (.thmInfo _) =>
      let axioms ← collectAxioms name
      let unexpected := axioms.filter (!allowed.contains ·)
      if axioms.contains `sorryAx then throwError "unfinished proof: {name}"
      if optional.contains name && !unexpected.isEmpty then
        throwError "additional axiom dependencies in the memcmp patch: {name}: {unexpected}"
      let record := Json.mkObj [
        ("theorem", toJson name.toString),
        ("axioms", toJson (axioms.map Name.toString)),
        ("additional_axioms", toJson (unexpected.map Name.toString))]
      logInfo m!"PROOF_AUDIT_JSON={record.compress}"
    | some _ => throwError "expected a theorem declaration: {name}"
