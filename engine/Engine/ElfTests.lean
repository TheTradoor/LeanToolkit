import Engine.Protocol

namespace Engine.ElfTests
private def check (ok : Bool) (name : String) : IO Unit :=
  unless ok do throw (IO.userError s!"ELF test failed: {name}")
private def get (x : Except String α) : IO α :=
  match x with | .ok value => pure value | .error e => throw (IO.userError e)
private def rejected (x : Except String α) : Bool :=
  match x with | .error _ => true | .ok _ => false

def run : IO Unit := do
  let code ← get (assemble #[⟨.movImm, 0, 0, 0, 99⟩, ⟨.exit, 0, 0, 0, 0⟩])
  let bytes ← get (Elf.pack code 1)
  let image ← get (Elf.load bytes)
  check (image.entryPc == 1 && image.text == code) "nonzero entry and exact text"
  let result ← get (Elf.execute bytes ByteArray.empty true 1)
  check (result.outcome == .returned 0 && result.state.pc == 1 && result.state.steps == 1)
    "entry instruction executes without prefix side effects"
  check (rejected (Elf.pack code 2) && rejected (execute code ByteArray.empty true 10 0 2))
    "library entrypoint bounds"
  for size in [:bytes.size] do
    check (rejected (Elf.load (bytes.extract 0 size))) "truncated library input"
  check (rejected (Elf.load (bytes ++ ByteArray.mk #[0]))) "trailing bytes"
  check (rejected (Elf.load (ByteArray.mk (Array.replicate (Elf.maxFileSize+1) 0))))
    "oversized library input"
  let memory := ByteArray.mk ((encodeWord 40 8) ++ (encodeWord 2 8))
  let nested ← get (Elf.pack (← get (assemble Examples.nestedCounter)))
  let result ← get (Elf.execute nested memory true 100)
  check (result.outcome == .returned 0 && read64 (commit memory result) 0 == 42)
    "nested calls through public ELF library"
  IO.println "ELF library tests passed"
end Engine.ElfTests
