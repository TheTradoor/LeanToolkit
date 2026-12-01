import Lean
import NativeCaller
open Lean LeanSVM

private def readBytes (j : Json) (name : String) : Except String ByteArray := do
  let values ← (← j.getObjVal? name).getArr?
  let mut bytes := ByteArray.empty
  for value in values do
    let n ← value.getNat?
    if n > 255 then throw s!"{name}: byte out of range"
    bytes := bytes.push n.toUInt8
  return bytes
private def write64 (bytes : ByteArray) (offset value : Nat) : ByteArray := Id.run do
  let mut result := bytes
  for i in [:8] do result := result.set! (offset + i) ((value >>> (8 * i)) % 256).toUInt8
  return result
private def copyAt (bytes : ByteArray) (offset : Nat) (source : ByteArray) : ByteArray := Id.run do
  let mut result := bytes
  for i in [:source.size] do result := result.set! (offset + i) source[i]!
  return result
private def bytesAt (state : SvmState) (pointer : UInt64) (size : Nat) : ByteArray :=
  ByteArray.mk ((List.range size).toArray.map (fun i => state.readU8 (pointer + i.toUInt64)))
private def byteJson (bytes : ByteArray) : Json := toJson (bytes.data.map UInt8.toNat)
private def evaluate (j : Json) : Except String Json := do
  let id ← j.getObjValAs? String "id"
  let data ← readBytes j "data"
  let originalAccounts ← (← j.getObjVal? "accounts").getArr?
  if originalAccounts.size != 2 then throw "CPI requires exactly two data accounts"
  let callee ← readBytes j "callee"
  if callee.size != 32 then throw "invalid callee address"
  let programAccount := Json.mkObj [("id", toJson "callee"), ("address", byteJson callee),
    ("owner", byteJson (ByteArray.mk (Array.replicate 32 0))), ("data", byteJson ByteArray.empty),
    ("signer", toJson false), ("writable", toJson false), ("executable", toJson true),
    ("lamports", toJson (50000000 : Nat))]
  let accounts := originalAccounts.push programAccount
  if accounts.size > 3 || data.size > 136 then throw "fixture exceeds supported bounds"
  let mut offsets : Array Nat := #[]
  let mut cursor := 8
  for account in accounts do
    let bytes ← readBytes account "data"
    if bytes.size > 64 then throw "account too large"
    offsets := offsets.push cursor
    cursor := cursor + ((bytes.size + 10343) / 8) * 8
  let mut buffer := ByteArray.mk (Array.replicate (cursor + 8 + data.size + 32) 0)
  buffer := write64 buffer 0 accounts.size
  for i in [:accounts.size] do
    let account := accounts[i]!
    let slot := offsets[i]!
    let initial ← readBytes account "data"
    let address ← readBytes account "address"
    let owner ← readBytes account "owner"
    if address.size != 32 || owner.size != 32 then throw "invalid pubkey length"
    buffer := buffer.set! slot 255
    buffer := buffer.set! (slot + 1) (if ← account.getObjValAs? Bool "signer" then 1 else 0)
    buffer := buffer.set! (slot + 2) (if ← account.getObjValAs? Bool "writable" then 1 else 0)
    buffer := buffer.set! (slot + 3) (if ← account.getObjValAs? Bool "executable" then 1 else 0)
    buffer := copyAt buffer (slot + 8) address
    buffer := copyAt buffer (slot + 40) owner
    buffer := write64 buffer (slot + 72) (← account.getObjValAs? Nat "lamports")
    buffer := write64 buffer (slot + 80) initial.size
    buffer := copyAt buffer (slot + 88) initial
    -- Current Agave aligned ABI serializes rent_epoch as u64::MAX.
    buffer := write64 buffer (slot + ((initial.size + 10343) / 8) * 8 - 8) 18446744073709551615
  buffer := write64 buffer cursor data.size
  buffer := copyAt buffer (cursor + 8) data
  buffer := copyAt buffer (cursor + 8 + data.size) (ByteArray.mk (Array.replicate 32 9))
  let base : UInt64 := 0x400000000
  let memory := buffer
  let before : SvmState := { mem := fun address => memory[(address - base).toNat]?.getD 0 }
  let context : CpiNative.Context := ⟨base + offsets[0]!.toUInt64, base + offsets[1]!.toUInt64⟩
  let (code, fault, committed) : Option Nat × Option String × SvmState :=
    match NativeCaller.entrypoint base context before with
    | .ok ((), after) => (some 0, none, after)
    | .error (.program code) => (some code.toNat, none, before)
    | .error (.runtime .privilegeEscalation) =>
      (none, some "InstructionError(0, PrivilegeEscalation)", before)
  let error := match fault, code with
    | some f, _ => some f
    | none, some 0 => none
    | none, some n =>
      let name := match n / 4294967296 with
        | 2 => "InvalidArgument" | 3 => "InvalidInstructionData"
        | 4 => "InvalidAccountData" | 5 => "AccountDataTooSmall"
        | 7 => "IncorrectProgramId" | 8 => "MissingRequiredSignature"
        | 24 => "ArithmeticOverflow" | _ => "UnmappedProgramError"
      some s!"InstructionError(0, {name})"
    | _, _ => some "UnmappedRuntimeFault"
  let mut result : Array Json := #[]
  let mut limitations : Array String := #[]
  for i in [:originalAccounts.size] do
    let original := accounts[i]!
    let slot := base + offsets[i]!.toUInt64
    let initial ← readBytes original "data"
    let address ← readBytes original "address"
    let owner ← readBytes original "owner"
    let signer ← original.getObjValAs? Bool "signer"
    let writable ← original.getObjValAs? Bool "writable"
    let executable ← original.getObjValAs? Bool "executable"
    let lamports ← original.getObjValAs? Nat "lamports"
    let bytes := bytesAt committed (slot + 88) initial.size
    let finalOwner := bytesAt committed (slot + 40) 32
    let finalLamports := (committed.readU64 (slot + 72)).toNat
    if bytes != initial && (!writable || owner != ByteArray.mk (Array.replicate 32 (if i == 0 then 9 else 10)) || executable) then
      limitations := limitations.push "unmodeled_account_write_permission"
    if (committed.readU64 (slot + 80)).toNat != initial.size then
      limitations := limitations.push "account_resizing"
    if finalOwner != owner || finalLamports != lamports ||
       bytesAt committed (slot + 8) 32 != address ||
       (committed.readU8 (slot + 1) != 0) != signer ||
       (committed.readU8 (slot + 2) != 0) != writable ||
       (committed.readU8 (slot + 3) != 0) != executable then
      limitations := limitations.push "unsupported_metadata_mutation"
    result := result.push (Json.mkObj [
      ("id", ← original.getObjVal? "id"), ("address", byteJson address),
      ("owner", byteJson finalOwner), ("signer", toJson signer), ("writable", toJson writable),
      ("executable", toJson (committed.readU8 (slot + 3) != 0)),
      ("lamports", toJson finalLamports), ("data", byteJson bytes)])
  return Json.mkObj [("id", toJson id), ("code", toJson code),
    ("runtime_error", toJson error), ("return_data", Json.null),
    ("accounts", Json.arr result), ("model_limitations", toJson limitations)]
def main (args : List String) : IO UInt32 := do
  let [path] := args | do
    IO.eprintln "usage: cpi-model FIXTURES.jsonl"
    return 2
  for line in (← IO.FS.readFile path).splitOn "\n" do
    if !line.isEmpty then
      match Json.parse line >>= evaluate with
      | .error message => IO.eprintln message; return 2
      | .ok result => IO.println result.compress
  return 0
