import LeanToolkit.Protocol

def main : IO UInt32 := do
  let input ← (← IO.getStdin).readToEnd
  let result := do
    if input.utf8ByteSize > 64 * 1024 * 1024 then
      throw "checker input exceeds 64 MiB"
    LeanToolkit.process (← Lean.Json.parse input)
  match result with
  | .error message =>
    (← IO.getStderr).putStrLn s!"Lean checker: {message}"
    return 2
  | .ok output =>
    (← IO.getStdout).putStrLn output.compress
    return 0
