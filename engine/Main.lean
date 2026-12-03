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

private def readBytes (path : String) (limit : Nat) : IO ByteArray := do
  let file ← IO.FS.Handle.mk (System.FilePath.mk path) .read
  let mut bytes := ByteArray.empty
  repeat
    let chunk ← file.read (limit + 1 - bytes.size).toUSize
    bytes := bytes ++ chunk
    if bytes.size > limit then throw (IO.userError "program file exceeds size limit")
    if chunk.isEmpty then return bytes

private def unwrap (value : Except String α) : IO α :=
  match value with | .ok x => pure x | .error e => throw (IO.userError e)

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
        | "weighted-batch" => pure Examples.weightedBatch
        | _ => throw (IO.userError "unknown example: use counter, transfer, nested-counter or weighted-batch")
      match assemble instructions with
      | .error e => throw (IO.userError e)
      | .ok bytes => writeNew output bytes; return 0
    | ["run", program, input] =>
      match runRequest (← readBytes program 32768) (← readJson input) with
      | .error e => throw (IO.userError e)
      | .ok (result, success) => IO.println result.compress; return if success then 0 else 1
    | ["pack-elf", program, entry, output] =>
      let entryPc ← match entry.toNat? with
        | some n => pure n | none => throw (IO.userError "entry PC must be a nonnegative integer")
      writeNew output (← unwrap (Elf.pack (← readBytes program 32768) entryPc))
      return 0
    | ["pack-elf-data", program, data, entry, output] =>
      let entryPc ← match entry.toNat? with
        | some n => pure n | none => throw (IO.userError "entry PC must be a nonnegative integer")
      writeNew output (← unwrap (Elf.packData (← readBytes program 32768) (← readBytes data 65536) entryPc))
      return 0
    | ["inspect-elf", program] =>
      let image ← unwrap (Elf.load (← readBytes program Elf.maxFileSize))
      IO.println (Elf.describe image).compress
      return 0
    | ["run-elf", program, input] =>
      let image ← unwrap (Elf.load (← readBytes program Elf.maxFileSize))
      let (result, success) ← unwrap (runRequest image.text (← readJson input) image.entryPc image.rodata)
      IO.println result.compress
      return if success then 0 else 1
    | _ =>
      IO.eprintln "usage: lean-engine assemble PROGRAM.json OUTPUT.bin | example counter|transfer|nested-counter|weighted-batch OUTPUT.bin | run PROGRAM.bin INPUT.json | pack-elf PROGRAM.bin ENTRY_PC OUTPUT.elf | pack-elf-data PROGRAM.bin DATA.bin ENTRY_PC OUTPUT.elf | inspect-elf PROGRAM.elf | run-elf PROGRAM.elf INPUT.json"
      return 2
  catch e => IO.eprintln e.toString; return 2
