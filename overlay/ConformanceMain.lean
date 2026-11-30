import Lean
import Conformance.Programs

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
  for i in [:8] do
    result := result.set! (offset + i) ((value >>> (8 * i)) % 256).toUInt8
  return result

private def copyAt (bytes : ByteArray) (offset : Nat) (source : ByteArray) : ByteArray := Id.run do
  let mut result := bytes
  for i in [:source.size] do
    result := result.set! (offset + i) source[i]!
  return result

private def byteJson (bytes : ByteArray) : Json :=
  toJson (bytes.data.map UInt8.toNat)

private def evaluate (j : Json) : Except String Json := do
  let id ← j.getObjValAs? String "id"
  let kind ← j.getObjValAs? String "kind"
  if kind != "memcmp" && kind != "arithmetic" then throw "unsupported fixture kind"
  let data ← readBytes j "data"
  let initial ← readBytes j "state"
  let writable ← j.getObjValAs? Bool "writable"
  if data.size > 136 || initial.size > 64 then throw "fixture exceeds supported bounds"
  -- Solana's aligned input layout, with one non-duplicate program-owned account.
  let afterAccount := 8 + ((initial.size + 10343) / 8) * 8
  let ixOffset := afterAccount + 8
  let programOffset := ixOffset + data.size
  let mut buffer := ByteArray.mk (Array.replicate (programOffset + 32) 0)
  buffer := write64 buffer 0 1
  buffer := buffer.set! 8 255
  buffer := buffer.set! 10 (if writable then 1 else 0)
  buffer := copyAt buffer 16 (ByteArray.mk (Array.replicate 32 8))
  buffer := copyAt buffer 48 (ByteArray.mk (Array.replicate 32 9))
  buffer := write64 buffer 80 2000000
  buffer := write64 buffer 88 initial.size
  buffer := copyAt buffer 96 initial
  buffer := write64 buffer afterAccount data.size
  buffer := copyAt buffer ixOffset data
  buffer := copyAt buffer programOffset (ByteArray.mk (Array.replicate 32 9))
  let base : UInt64 := 0x400000000
  let memory := buffer
  let state : SvmState := { mem := fun address => memory[(address - base).toNat]?.getD 0 }
  let entry := if kind == "memcmp" then Conformance.memcmpEntry else Conformance.arithmeticEntry
  let (code, after) := SolanaM.runEntry (entry base) state
  -- Compare committed program state. Transaction fees are outside this projection.
  let committed := if code == 0 then after else state
  let bytes := ByteArray.mk ((List.range initial.size).toArray.map
    (fun i => committed.readU8 (base + 96 + i.toUInt64)))
  return Json.mkObj [
    ("id", toJson id), ("code", toJson code.toNat),
    ("data", byteJson bytes),
    ("lamports", toJson (committed.readU64 (base + 80)).toNat)]

def main (args : List String) : IO UInt32 := do
  let [path] := args | do
    IO.eprintln "usage: conformance-model FIXTURES.jsonl"
    return 2
  let content ← IO.FS.readFile path
  for line in content.splitOn "\n" do
    if !line.isEmpty then
      match Json.parse line >>= evaluate with
      | .error message =>
        IO.eprintln message
        return 2
      | .ok result => IO.println result.compress
  return 0
