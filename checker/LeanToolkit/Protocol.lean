import LeanToolkit.Core

namespace LeanToolkit
open Lean

def protocolVersion : String := "leantoolkit/verdict-v1"

private def field [FromJson α] (j : Json) (name : String) : Except String α := do
  fromJson? (← j.getObjVal? name)

private def ensure (p : Bool) (message : String) : Except String Unit :=
  if p then .ok () else .error message

private def exactKeys (j : Json) (keys : List String) : Except String Unit := do
  let obj ← j.getObj?
  ensure (obj.size == keys.length && keys.all (obj.contains ·)) "unexpected or missing object fields"

private def accountKeys (j : Json) : Except String Unit := do
  let xs : Array Json ← field j "accounts"
  for a in xs do
    exactKeys a ["id", "address", "owner", "signer", "writable", "executable", "lamports", "data"]

private def u64 (n : Nat) : Bool := n < 2^64
private def bytes (xs : List Nat) (limit : Nat) : Bool :=
  xs.length ≤ limit && xs.all (· < 256)
private def codeOK (code : Option Nat) : Bool := code.all u64

private def single (j : Json) : Except String SingleState := do
  let s : SingleState ← fromJson? j
  ensure (codeOK s.code && u64 s.lamports && bytes s.data 64) "invalid single-account state"
  return s

private def accountsOK (xs : List Account) : Bool :=
  xs.length ≤ 32 && xs.all (fun a =>
    !a.id.isEmpty && a.id.length ≤ 120 &&
    bytes a.address 32 && a.address.length == 32 &&
    bytes a.owner 32 && a.owner.length == 32 &&
    u64 a.lamports && bytes a.data 10304)

private def accountState (j : Json) : Except String AccountState := do
  accountKeys j
  let s : AccountState ← fromJson? j
  ensure (codeOK s.code && accountsOK s.accounts) "invalid account observation"
  return s

private def observation (j : Json) : Except String Observation := do
  accountKeys j
  let ret ← j.getObjVal? "return_data"
  unless ret == .null do exactKeys ret ["program_id", "data"]
  let s : Observation ← fromJson? j
  ensure (codeOK s.code && accountsOK s.accounts) "invalid upgrade observation"
  ensure ((s.code == some 0) == s.runtime_error.isNone) "inconsistent result code/error"
  ensure (s.runtime_error.all (fun x => !x.isEmpty && x.length ≤ 1024)) "invalid runtime error"
  ensure (s.return_data.all (fun r => bytes r.program_id 32 && r.program_id.length == 32 &&
    !r.data.isEmpty && bytes r.data 1024)) "invalid return data"
  return s

private def checkId (expected : String) (j : Json) : Except String Unit := do
  let actual : String ← field j "id"
  ensure (actual == expected) "observation ID/order differs from fixture"

private def compute (j : Json) : Except String Nat := do
  let n : Nat ← field j "compute_units"
  ensure (u64 n) "invalid compute units"
  return n

private def checkCase (profile : String) (j : Json) : Except String Json := do
  let id : String ← field j "id"
  ensure (!id.isEmpty && id.length ≤ 120) "invalid fixture ID"
  let expected ← j.getObjVal? "expected"
  let reasons ← if profile == "upgrade" then do
    let a ← j.getObjVal? "baseline"
    let b ← j.getObjVal? "candidate"
    checkId id a
    checkId id b
    let limit : Nat ← field j "max_compute_units"
    let increase : Nat ← field j "max_compute_increase"
    let acu ← compute a
    let bcu ← compute b
    ensure (limit > 0 && limit ≤ 1400000 && increase ≤ 1400000 &&
      acu ≤ 1400000 && bcu ≤ 1400000) "invalid upgrade compute budget"
    let c : UpgradeCase := {
      expected := ← observation expected
      candidate_expected := ← observation (← j.getObjVal? "candidate_expected")
      baseline := ← observation a
      candidate := ← observation b
      baseline_cu := acu, candidate_cu := bcu
      max_compute_increase := increase, max_compute_units := limit }
    pure (upgradeReasons c)
  else do
    let m ← j.getObjVal? "model"
    let r ← j.getObjVal? "runtime"
    checkId id m
    checkId id r
    if profile == "builtin" || profile == "external" then do
      let c : SingleCase := {
        expected := ← single expected
        model := ← single m
        runtime := ← single r
        owner_unchanged := ← field r "owner_unchanged"
        executable_unchanged := ← field r "executable_unchanged"
        runtime_error := ← field r "runtime_error" }
      ensure c.expected.code.isSome "expected program code is missing"
      pure (singleReasons (profile == "external") c)
    else if profile == "cpi" then do
      let c : CpiCase := {
        expected := ← observation expected
        model := ← observation m
        runtime := ← observation r
        model_limitations := ← field m "model_limitations" }
      pure (cpiReasons c)
    else if profile == "accounts" then do
      let c : AccountCase := {
        expected := ← accountState expected
        model := ← accountState m
        runtime := ← accountState r
        model_limitations := ← field m "model_limitations"
        runtime_error := ← field r "runtime_error" }
      pure (accountReasons c)
    else if profile == "matrix" then do
      let i ← j.getObjVal? "independent"
      checkId id i
      let c : MatrixCase := {
        expected := ← accountState expected
        model := ← accountState m
        reference := ← accountState r
        independent := ← accountState i
        model_limitations := ← field m "model_limitations"
        reference_cu := ← compute r
        independent_cu := ← compute i
        require_cu_match := ← field j "require_cu_match" }
      ensure c.expected.code.isSome "expected program code is missing"
      let error : Option String ← field r "runtime_error"
      ensure ((c.reference.code == some 0) == error.isNone) "inconsistent reference code/error"
      let status : Nat ← field i "status"
      ensure (u64 status && (if status == 0 then c.independent.code == some 0
        else if status == 9 then c.independent.code.isSome && c.independent.code != some 0
        else c.independent.code.isNone)) "inconsistent independent status/code"
      pure (matrixReasons c)
    else throw "unknown checker profile"
  return Json.mkObj [("id", toJson id), ("passed", toJson (accepts reasons)),
    ("reasons", toJson reasons)]

def process (request : Json) : Except String Json := do
  exactKeys request ["protocol", "profile", "cases"]
  let version : String ← field request "protocol"
  ensure (version == protocolVersion) "unsupported checker protocol"
  let profile : String ← field request "profile"
  ensure (["builtin", "external", "accounts", "matrix", "upgrade", "cpi"].contains profile) "unknown checker profile"
  let cases : Array Json ← field request "cases"
  ensure (!cases.isEmpty && cases.size ≤ 25000) "expected 1..25000 cases"
  let mut ids : Std.HashSet String := {}
  let mut rows := #[]
  for c in cases do
    let id : String ← field c "id"
    ensure (!ids.contains id) "duplicate fixture ID"
    ids := ids.insert id
    rows := rows.push (← checkCase profile c)
  return Json.mkObj [("protocol", toJson protocolVersion), ("results", .arr rows)]

end LeanToolkit
