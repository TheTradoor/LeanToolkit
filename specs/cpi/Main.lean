import CpiSpec
open Lean CpiSpec

private def field [FromJson α] (j : Json) (name : String) : Except String α := do
  fromJson? (← j.getObjVal? name)

private def evaluate (j : Json) : Except String Json := do
  let keys := ["caller", "callee", "amount", "op", "instructionValid", "callerOwner",
    "callerWritable", "callerSize", "calleeIdentity", "calleeOwner", "calleeWritable",
    "calleeSize", "signer", "authority"]
  let obj ← j.getObj?
  unless obj.size == keys.length && keys.all (obj.contains ·) do
    throw "unexpected or missing CPI input fields"
  let i : Input := {
    before := ⟨← field j "caller", ← field j "callee"⟩
    amount := ← field j "amount", op := ← field j "op"
    instructionValid := ← field j "instructionValid"
    callerOwner := ← field j "callerOwner", callerWritable := ← field j "callerWritable"
    callerSize := ← field j "callerSize", calleeIdentity := ← field j "calleeIdentity"
    calleeOwner := ← field j "calleeOwner", calleeWritable := ← field j "calleeWritable"
    calleeSize := ← field j "calleeSize", signer := ← field j "signer"
    authority := ← field j "authority" }
  unless i.before.caller ≤ maxU64 && i.before.callee ≤ maxU64 && i.amount ≤ maxU64 &&
      i.op ≤ 255 && i.callerSize ≤ 64 && i.calleeSize ≤ 64 do
    throw "CPI input exceeds the bounded contract"
  let state := committed i
  let (kind, code, err) : String × Option Nat × Option String := match outcome i with
    | .success => ("success", some 0, none)
    | .programError code =>
      let label := match code with
        | 2 => "InvalidArgument" | 3 => "InvalidInstructionData"
        | 4 => "InvalidAccountData" | 5 => "AccountDataTooSmall"
        | 7 => "IncorrectProgramId" | 8 => "MissingRequiredSignature"
        | 24 => "ArithmeticOverflow" | _ => "UnmappedProgramError"
      ("program_error", some (code * 4294967296), some s!"InstructionError(0, {label})")
    | .privilegeEscalation => ("runtime_fault", none, some "InstructionError(0, PrivilegeEscalation)")
  return Json.mkObj [("kind", toJson kind), ("code", toJson code), ("runtime_error", toJson err),
    ("caller", toJson state.caller), ("callee", toJson state.callee)]

def main : IO UInt32 := do
  let text ← (← IO.getStdin).readToEnd
  let result := do
    if text.utf8ByteSize > 4096 then throw "CPI input exceeds 4 KiB"
    evaluate (← Json.parse text)
  match result with
  | .error message => IO.eprintln message; return 2
  | .ok value => IO.println value.compress; return 0
