import Records
import Engine.Protocol
open Lean LeanCompiler

private def unwrap (result : Except String α) : IO α :=
  match result with | .ok value => pure value | .error message => throw (IO.userError message)

def main (args : List String) : IO UInt32 := do
  try
    match args with
    | ["compile", destination] =>
      let result ← unwrap (compile Records.program)
      let file ← IO.FS.Handle.mk destination .writeNew
      file.write result.elf
      IO.println (Json.mkObj [
        ("format", toJson "lean-compiler/artifact-v1"),
        ("instructions", toJson result.instructions),
        ("stack_bytes", toJson result.stackBytes),
        ("elf_bytes", toJson result.elf.size)]).compress
      return 0
    | ["run", input] =>
      let file ← IO.FS.Handle.mk input .read
      let mut bytes := ByteArray.empty
      repeat
        let chunk ← file.read (1048577 - bytes.size).toUSize
        bytes := bytes ++ chunk
        if bytes.size > 1048576 then throw (IO.userError "input exceeds 1 MiB")
        if chunk.isEmpty then break
      let some content := String.fromUTF8? bytes
        | throw (IO.userError "input must be valid UTF-8")
      let json ← unwrap (Json.parse content)
      let result ← unwrap (compile Records.program)
      let (output, success) ← unwrap (Engine.runRequest result.bytecode json)
      IO.println output.compress
      return if success then 0 else 1
    | _ =>
      IO.eprintln "usage: weighted-records compile OUTPUT.elf | run INPUT.json"
      return 2
  catch e => IO.eprintln e.toString; return 2
