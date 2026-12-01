import Comparison
open Lean CpiComparison

def main : IO UInt32 := do
  let text ← (← IO.getStdin).readToEnd
  let result : Except String (List Case) := do
    if text.utf8ByteSize > 1048576 then throw "comparison exceeds 1 MiB"
    fromJson? (← Json.parse text)
  match result with
  | .error message => IO.eprintln message; return 2
  | .ok cases => IO.println (toJson (cases.map accepts)).compress; return 0
