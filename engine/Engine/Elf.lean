import Engine.Runtime

namespace Engine.Elf

/-- A deliberately narrow, relocation-free sBPF V3 ELF profile. Headers are
validated before any text is returned. No foreign loader or VM is invoked. -/
def profile : String := "lean-engine/elf-v3-text-v1"
def textOffset : Nat := 120
def maxFileSize : Nat := textOffset + 32768

structure Image where
  text : ByteArray
  entryPc : Nat

private def ident : ByteArray :=
  ByteArray.mk #[0x7f, 0x45, 0x4c, 0x46, 2, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]

/-- All fixed fields fit in the 120 bytes checked here. Arithmetic is in Nat,
so malicious u64 offsets cannot wrap into an accepted in-file range. -/
def load (bytes : ByteArray) : Except String Image := do
  unless bytes.size ≥ textOffset && bytes.size ≤ maxFileSize do
    throw "ELF size is outside the supported bounds"
  unless bytes.extract 0 16 == ident do throw "unsupported ELF identification"
  unless word bytes 16 2 == 3 && word bytes 18 2 == 247 && word bytes 20 4 == 1 &&
      word bytes 48 4 == 3 do
    throw "expected ET_DYN, EM_BPF, ELF version 1 and sBPF V3"
  unless word bytes 32 8 == 64 && word bytes 52 2 == 64 &&
      word bytes 54 2 == 56 && word bytes 56 2 == 1 do
    throw "expected one program header immediately after the ELF header"
  unless word bytes 40 8 == 0 && word bytes 58 2 == 0 &&
      word bytes 60 2 == 0 && word bytes 62 2 == 0 do
    throw "section tables, symbols and relocations are unsupported"
  unless word bytes 64 4 == 1 && word bytes 68 4 == 1 &&
      word bytes 72 8 == textOffset && word bytes 80 8 == codeBase.toNat &&
      word bytes 88 8 == codeBase.toNat && word bytes 112 8 == 8 do
    throw "expected one execute-only PT_LOAD at the fixed text address, alignment 8"
  let size := word bytes 96 8
  unless size > 0 && size ≤ 32768 && size % 8 == 0 &&
      word bytes 104 8 == size && textOffset + size == bytes.size do
    throw "invalid text extent, zero-fill or trailing ELF data"
  let entry := word bytes 24 8
  unless entry ≥ codeBase.toNat && entry < codeBase.toNat + size && entry % 8 == 0 do
    throw "ELF entrypoint must name an aligned instruction inside text"
  let text := bytes.extract textOffset (textOffset + size)
  let _ ← decode text
  return ⟨text, (entry - codeBase.toNat) / 8⟩

/-- Package already assembled instructions, without compiling or relocating.
The accepted profile is canonical, making the output independently inspectable. -/
def pack (text : ByteArray) (entryPc : Nat := 0) : Except String ByteArray := do
  let program ← decode text
  unless entryPc < program.size do throw "entrypoint is outside bytecode"
  let fields : List (Nat × Nat) := [
    (3, 2), (247, 2), (1, 4), (codeBase.toNat + entryPc * 8, 8),
    (64, 8), (0, 8), (3, 4), (64, 2), (56, 2), (1, 2), (0, 2), (0, 2), (0, 2),
    (1, 4), (1, 4), (textOffset, 8), (codeBase.toNat, 8), (codeBase.toNat, 8),
    (text.size, 8), (text.size, 8), (8, 8)]
  let headers := fields.foldl (fun b (value, size) =>
    b ++ ByteArray.mk (encodeWord (Int.ofNat value) size)) ident
  return headers ++ text

def describe (image : Image) : Lean.Json := Lean.Json.mkObj [
  ("format", Lean.toJson profile), ("sbpf_version", Lean.toJson (3 : Nat)),
  ("text_offset", Lean.toJson textOffset), ("text_address", Lean.toJson codeBase.toNat),
  ("text_bytes", Lean.toJson image.text.size),
  ("instructions", Lean.toJson (image.text.size / 8)),
  ("entry_pc", Lean.toJson image.entryPc),
  ("entry_address", Lean.toJson (codeBase.toNat + image.entryPc * 8))]

def execute (bytes memory : ByteArray) (writable : Bool) (fuel : Nat)
    (traceLimit : Nat := 64) : Except String Execution := do
  let image ← load bytes
  Engine.execute image.text memory writable fuel traceLimit image.entryPc

end Engine.Elf
