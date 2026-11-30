import LeanSVM
import LeanSVM.Compiler.Lower

open Lean Lean.Compiler.LCNF LeanSVM.Compiler

-- Construct the exact LCNF continuation changed in 3b8be71: the recursive
-- call's result is not the variable returned by the continuation. Ordinary
-- source programs can lose this shape during Lean's dead-code elimination.
-- This is a structural lowering regression, not a source-level runtime witness.
run_cmd do
  let env ← getEnv
  let cursor : FVarId := ⟨`testCursor⟩
  let count : FVarId := ⟨`testCount⟩
  let retained : FVarId := ⟨`testRetained⟩
  let result : FVarId := ⟨`testResult⟩
  let call : LetDecl .pure := {
    fvarId := result
    binderName := `result
    type := mkApp (mkConst ``LeanSVM.SvmStep) (mkConst ``UInt64)
    value := .const ``LeanSVM.Input.skipAccounts [] #[.fvar cursor, .fvar count, .erased]
  }
  let code : Code .pure := .let call (.return retained)
  let values : Std.HashMap FVarId Val := ({} : Std.HashMap FVarId Val)
    |>.insert cursor (.reg 0) |>.insert count (.reg 1) |>.insert retained (.reg 2)
  let onReturn : Val → LowerM Unit := fun value => do
    match value with
    | .reg 2 => pure ()
    | _ => throw "continuation did not preserve the unrelated return value"
  let initial : LowerState := {
    env
    blocks := #[{ id := 0, params := #[0, 1, 2] }]
    nextVReg := 3
  }
  match (lowerCode code values {} onReturn 100000).run initial with
  | .error message => throwError "lowering failed: {message}"
  | .ok (_, state) =>
    let join := state.blocks[state.curBlock]!
    logInfo m!"LOOP_JOIN_PARAMS={join.params.size}"
    unless state.outlinedHelpers.isEmpty do throwError "recursive call was outlined"
    unless state.activeRecLoops.isEmpty do throwError "recursive loop state was not restored"
    unless join.params.size == 2 do
      throwError "loop join must retain both constructor tag and payload"
    logInfo "PASS non-tail recursive join retains tag and payload"
