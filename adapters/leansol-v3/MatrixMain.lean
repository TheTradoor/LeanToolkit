import RunProgram
import Encoding.Json

/-!
Local observation adapter for MidTermDev/lean-Solana-client at the revision
in source-lock.json. Uses its unmodified loader and Sbpf.process implementation.
No gossip client is started. Inputs are validated by runtime_matrix.py.
-/

def bytesJson (data : ByteArray) : String := Id.run do
  let mut out := "["
  for i in [0:data.size] do
    if i > 0 then out := out ++ ","
    out := out ++ toString data[i]!
  return out ++ "]"

def boolJson (value : Bool) : String := if value then "true" else "false"

def main : IO Unit := do
  let argc ← Sys.argc
  if argc < 4 || argc > 7 then
    RunProgram.fail "expected PROGRAM.so DATAHEX PROGRAMHEX [ID:KEYHEX:OWNERHEX:LAMPORTS:DATAHEX:FLAGS]"
  let path ← Sys.arg 1
  let data := Hex.decode (← Sys.arg 2)
  let programId := Hex.decode (← Sys.arg 3)
  let elf ← Sys.readFile path 0x1000000
  if elf.size == 0 then RunProgram.fail "empty program"
  let program := Sbpf.load elf
  if program.error != "" then RunProgram.fail program.error
  let machine := { (Sbpf.Machine.create ⟨0, 0, 0, 0, 0⟩ 200000).add programId program with interpret := true }
  let mut accounts : Array Sbpf.Account := #[]
  let mut metas : Array Sbpf.Meta := #[]
  let mut names : Array String := #[]
  for i in [4:argc] do
    let parts := RunProgram.split (← Sys.arg i) 58
    if parts.size != 6 then RunProgram.fail "invalid account specification"
    let key := Hex.decode parts[1]!
    let owner := Hex.decode parts[2]!
    let lamports := match RunProgram.number parts[3]! with
      | some n => n
      | none => 0
    let flags := parts[5]!
    let signer := flags == "s" || flags == "sw"
    let writable := flags == "w" || flags == "sw"
    metas := metas.push ⟨accounts.size, signer, writable⟩
    accounts := accounts.push ⟨key, owner, lamports, Hex.decode parts[4]!, false⟩
    names := names.push parts[0]!
  let st := Sbpf.process machine accounts programId metas data
  let code := if st.status == Sbpf.finished then "0"
    else if st.status == Sbpf.programFailed then toString st.r0 else "null"
  let mut out := "{\"code\":" ++ code ++ ",\"compute_units\":" ++ toString st.units
  out := out ++ ",\"status\":" ++ toString st.status ++ ",\"outcome\":" ++ Json.quote (Sbpf.outcome st)
  out := out ++ ",\"accounts\":["
  for i in [0:st.accounts.size] do
    if i > 0 then out := out ++ ","
    let account := st.accounts[i]!
    let meta := metas[i]!
    out := out ++ "{\"id\":" ++ Json.quote names[i]! ++ ",\"address\":" ++ bytesJson account.key
    out := out ++ ",\"owner\":" ++ bytesJson account.owner ++ ",\"lamports\":" ++ toString account.lamports
    out := out ++ ",\"signer\":" ++ boolJson meta.signer ++ ",\"writable\":" ++ boolJson meta.writable
    out := out ++ ",\"executable\":" ++ boolJson account.executable ++ ",\"data\":" ++ bytesJson account.data ++ "}"
  IO.println (out ++ "]}")
