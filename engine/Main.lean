import Engine.Protocol
open Lean Engine

private def readJson (path : String) : IO Json := do
  let info ← (System.FilePath.mk path).metadata
  if info.byteSize > 1048576 then throw (IO.userError "JSON input exceeds 1 MiB")
  match Json.parse (← IO.FS.readFile path) with
  | .error e => throw (IO.userError e)
  | .ok j => return j

private def writeNew (path : String) (bytes : ByteArray) : IO Unit := do
  let file ← IO.FS.Handle.mk (System.FilePath.mk path) .writeNew
  file.write bytes

def main (args : List String) : IO UInt32 := do
  try
    match args with
    | ["assemble", input, output] =>
      match parseProgram (← readJson input) with
      | .error e => throw (IO.userError e)
      | .ok bytes => writeNew output bytes; return 0
    | ["example", name, output] =>
      let instructions ← match name with
        | "counter" => pure Examples.counter | "transfer" => pure Examples.transfer
        | "nested-counter" => pure Examples.nestedCounter
        | _ => throw (IO.userError "unknown example: use counter, transfer or nested-counter")
      match assemble instructions with
      | .error e => throw (IO.userError e)
      | .ok bytes => writeNew output bytes; return 0
    | ["run", program, input] =>
      if (← (System.FilePath.mk program).metadata).byteSize > 32768 then
        throw (IO.userError "bytecode exceeds 32 KiB")
      match runRequest (← IO.FS.readBinFile program) (← readJson input) with
      | .error e => throw (IO.userError e)
      | .ok (result, success) => IO.println result.compress; return if success then 0 else 1
    | _ =>
      IO.eprintln "usage: lean-engine assemble PROGRAM.json OUTPUT.bin | example counter|transfer|nested-counter OUTPUT.bin | run PROGRAM.bin INPUT.json"
      return 2
  catch e => IO.eprintln e.toString; return 2
