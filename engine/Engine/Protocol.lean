import Engine.Examples
import Engine.Elf
open Lean
namespace Engine

structure StackWord where
  offset : Nat
  value : Nat
  deriving ToJson

/-- Lossless sparse snapshot: omitted aligned u64 words are zero. This memory
is diagnostic only and is freshly zeroed for every execution. -/
def stackWords (stack : ByteArray) : Array StackWord := Id.run do
  let mut result := #[]
  for wordIndex in [:stack.size / 8] do
    let offset := wordIndex * 8
    let value := read64 stack offset
    if value != 0 then result := result.push ⟨offset, value.toNat⟩
  return result

def exactKeys (j : Json) (keys : List String) : Except String Unit := do
  let object ← j.getObj?
  unless object.size == keys.length && keys.all (object.contains ·) do
    throw "unknown or missing fields"

def parseProgram (j : Json) : Except String ByteArray := do
  exactKeys j ["format", "instructions"]
  unless (← j.getObjValAs? String "format") == "lean-engine/program-v1" do throw "unknown program format"
  let values ← (← j.getObjVal? "instructions").getArr?
  let mut instructions := #[]
  for value in values do
    exactKeys value ["op", "dst", "src", "offset", "imm"]
    instructions := instructions.push (← fromJson? value)
  assemble instructions

def runRequest (program : ByteArray) (j : Json) (entryPc : Nat := 0) (rodata : ByteArray := ByteArray.empty) : Except String (Json × Bool) := do
  exactKeys j ["format", "memory", "writable", "fuel", "trace_limit"]
  unless (← j.getObjValAs? String "format") == "lean-engine/input-v1" do throw "unknown input format"
  let values ← j.getObjValAs? (Array Nat) "memory"
  unless values.size ≤ 65536 && values.all (· < 256) do throw "invalid input memory"
  let memory := ByteArray.mk (values.map Nat.toUInt8)
  let result ← execute program memory (← j.getObjValAs? Bool "writable")
    (← j.getObjValAs? Nat "fuel") (← j.getObjValAs? Nat "trace_limit") entryPc rodata
  let (code, fault) : Option Nat × Option String := match result.outcome with
    | .returned n => (some n.toNat, none)
    | .fault kind => (none, some kind.label)
  let success := result.outcome == .returned 0
  let output := Json.mkObj [("format", toJson "lean-engine/execution-v1"),
    ("status", toJson (if success then "committed" else if fault.isSome then "fault" else "program_error")),
    ("return_code", toJson code), ("fault", toJson fault),
    ("pc", toJson result.state.pc), ("steps", toJson result.state.steps),
    ("registers", toJson (result.state.registers.map UInt64.toNat)),
    ("memory", toJson ((commit memory result).data.map UInt8.toNat)),
    ("staged_memory", toJson (result.state.memory.data.map UInt8.toNat)),
    ("call_depth", toJson result.state.frames.size),
    ("stack_words", toJson (stackWords result.state.stack)),
    ("trace", toJson result.trace), ("trace_truncated", toJson (decide (result.state.steps > result.trace.size)))]
  return (output, success)
end Engine
