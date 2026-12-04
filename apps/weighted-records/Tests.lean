import Records
import Engine.Examples
open Lean LeanCompiler

private def unwrap (x : Except String α) : IO α :=
  match x with | .ok a => pure a | .error e => throw (IO.userError e)
private def ensure (b : Bool) (message : String) : IO Unit :=
  unless b do throw (IO.userError message)

private def readWord (b : ByteArray) (start : Nat) : Nat :=
  (List.range 8).foldr (fun i value => value*256+b[start+i]!.toNat) 0
private def writeWord (b : ByteArray) (start value : Nat) : ByteArray :=
  (List.range 8).foldl (fun data i => data.set! (start+i) (value / 256^i % 256).toUInt8) b
private def input (records : List (Nat × Nat × Nat)) : ByteArray := Id.run do
  let mut b := ByteArray.mk (Array.replicate (16+records.length*32) 0xa5)
  b := writeWord b 0 records.length
  for (v,m,d) in records, i in [:records.length] do
    b := writeWord (writeWord (writeWord b (16+i*32) v) (24+i*32) m) (32+i*32) d
  return b

-- Mathematical Nat arithmetic: no generated instructions or machine-word arithmetic.
private def oracle (initial : ByteArray) (writable : Bool) : Engine.Outcome × ByteArray := Id.run do
  let mut b := initial
  if b.size < 8 then return (.fault .readAccess,b)
  let count := readWord b 0
  if count > 16 then return (.returned 1,b)
  let mut total := 0
  for i in [:count] do
    let start := 16+i*32
    if start+24 > b.size then return (.fault .readAccess,b)
    let v := readWord b start
    let m := readWord b (start+8)
    let d := readWord b (start+16)
    if d == 0 || v*m > 18446744073709551615 then return (.returned 1,b)
    let result := (v*m+d-1)/d
    if total+result > 18446744073709551615 then return (.returned 1,b)
    total := total+result
    if !writable || start+32 > b.size then return (.fault .writeAccess,b)
    b := writeWord b (start+24) result
  if !writable || b.size < 16 then return (.fault .writeAccess,b)
  return (.returned 0,writeWord b 8 total)

private def check (compiled : Compiled) (manual : ByteArray) (memory : ByteArray)
    (writable := true) : IO Engine.Execution := do
  let (expected,staged) := oracle memory writable
  let committed := if expected == .returned 0 then staged else memory
  let source ← unwrap (Source.interpret Records.program memory writable)
  ensure (source.outcome == expected && source.staged == staged && source.committed == committed)
    "source differs from mathematical oracle"
  let raw ← unwrap (Engine.execute compiled.bytecode memory writable 100000 0)
  let elf ← unwrap (Engine.Elf.execute compiled.elf memory writable 100000 0)
  let reference ← unwrap (Engine.execute manual memory writable 100000 0)
  for execution in [raw,elf,reference] do
    ensure (execution.outcome == expected && execution.state.memory == staged &&
      Engine.commit memory execution == committed) "compiled/manual execution differs from oracle"
  return raw

def main : IO Unit := do
  let compiled ← unwrap (compile Records.program)
  let manual ← unwrap (Engine.assemble Engine.Examples.weightedBatch)
  let sample := input [(120,3,10),(75,2,8),(8,5,3)]
  let success ← check compiled manual sample
  ensure (readWord success.state.memory 8 == 69 && readWord success.state.memory 40 == 36 &&
    readWord success.state.memory 72 == 19 && readWord success.state.memory 104 == 14) "sample outputs"
  let mut cases := 1
  for records in [[], [(0,0,1)], [(18446744073709551615,1,1)],
      [(18446744073709551615,1,18446744073709551615)],
      [(18446744073709551615,2,1)], [(1,1,0)],
      [(101,7,20),(55,2,0)], [(18446744073709551615,1,1),(1,1,1)],
      List.replicate 16 (1,2,3), List.replicate 17 (1,2,3)] do
    let _ ← check compiled manual (input records)
    cases := cases+1
  for size in [:sample.size+1] do
    for writable in [true,false] do
      let _ ← check compiled manual (sample.extract 0 size) writable
      cases := cases+1
  let _ ← check compiled manual (writeWord sample 0 18446744073709551615)
  let _ ← check compiled manual (sample ++ ByteArray.mk #[17,88,255,9])
  cases := cases+2
  let mut seed : UInt64 := 94871
  for i in [:200] do
    let mut records := []
    for _ in [:i%17] do
      seed := seed*6364136223846793005+1442695040888963407
      let v := if i%5 == 0 then seed.toNat else seed.toNat%100000
      seed := seed*6364136223846793005+1442695040888963407
      records := records ++ [(v,seed.toNat%1000,(seed.toNat/1000)%31)]
    let _ ← check compiled manual (input records)
    cases := cases+1
  let late := input [(120,3,10),(75,2,8),(8,5,0)]
  let failure ← check compiled manual late
  ensure (failure.outcome == .returned 1 && failure.state.memory != late &&
    Engine.commit late failure == late) "late rejection must roll back earlier output"
  let mut fuelCases := 0
  for fuel in [1,100,300,500,success.state.steps-1] do
    let result ← unwrap (Engine.execute compiled.bytecode sample true fuel 0)
    ensure (result.outcome == .fault .budget && Engine.commit sample result == sample)
      "fuel exhaustion must roll back"
    fuelCases := fuelCases+1
  let exact ← unwrap (Engine.execute compiled.bytecode sample true success.state.steps 0)
  ensure (exact.outcome == .returned 0) "exact fuel boundary"
  IO.println (Json.mkObj [("format",toJson "lean-compiler/weighted-records-tests-v1"),
    ("oracle_cases",toJson (cases+1)), ("execution_paths_per_case",toJson (4 : Nat)),
    ("fuel_controls",toJson (fuelCases+1)), ("instructions",toJson compiled.instructions),
    ("stack_bytes",toJson compiled.stackBytes), ("sample_steps",toJson success.state.steps),
    ("sample_outputs",toJson ([36,19,14] : List Nat)), ("sample_total",toJson (69 : Nat)),
    ("status",toJson "pass")]).compress
