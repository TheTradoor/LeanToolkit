import Lean

/-! Original implementation of a deliberately small sBPF v3 instruction profile.
Encoding reference: solana-sbpf 0.23.0, src/ebpf.rs and src/program.rs.
This is a raw text-section decoder, not an ELF loader or a full SVM verifier. -/
namespace Engine
open Lean

inductive Op where
  | movImm | movReg | addImm | addReg | subImm | subReg
  | load8 | load16 | load32 | store8 | store16 | store32 | load64 | store64 | jump | eqImm | eqReg | ltReg | callImm | callReg | exit
  | mulImm | mulReg | divImm | divReg | modImm | modReg | orImm | orReg | andImm | andReg | xorImm | xorReg | lshImm | lshReg | rshImm | rshReg | arshImm | arshReg | gtImm | gtReg | geImm | geReg | setImm | setReg | neImm | neReg | sgtImm | sgtReg | sgeImm | sgeReg | ltImm | leImm | leReg | sltImm | sltReg | sleImm | sleReg
  deriving BEq, DecidableEq, Repr, Inhabited

def Op.byte : Op → Nat
  | .movImm => 0xb7 | .movReg => 0xbf | .addImm => 0x07 | .addReg => 0x0f
  | .subImm => 0x17 | .subReg => 0x1f | .load64 => 0x79 | .store64 => 0x7b
  | .load8 => 0x71 | .load16 => 0x69 | .load32 => 0x61
  | .store8 => 0x73 | .store16 => 0x6b | .store32 => 0x63
  | .jump => 0x05 | .eqImm => 0x15 | .eqReg => 0x1d | .ltReg => 0xad
  | .callImm => 0x85 | .callReg => 0x8d | .exit => 0x95

  | .mulImm => 0x27
  | .mulReg => 0x2f
  | .divImm => 0x37
  | .divReg => 0x3f
  | .modImm => 0x97
  | .modReg => 0x9f
  | .orImm => 0x47
  | .orReg => 0x4f
  | .andImm => 0x57
  | .andReg => 0x5f
  | .xorImm => 0xa7
  | .xorReg => 0xaf
  | .lshImm => 0x67
  | .lshReg => 0x6f
  | .rshImm => 0x77
  | .rshReg => 0x7f
  | .arshImm => 0xc7
  | .arshReg => 0xcf
  | .gtImm => 0x25
  | .gtReg => 0x2d
  | .geImm => 0x35
  | .geReg => 0x3d
  | .setImm => 0x45
  | .setReg => 0x4d
  | .neImm => 0x55
  | .neReg => 0x5d
  | .sgtImm => 0x65
  | .sgtReg => 0x6d
  | .sgeImm => 0x75
  | .sgeReg => 0x7d
  | .ltImm => 0xa5
  | .leImm => 0xb5
  | .leReg => 0xbd
  | .sltImm => 0xc5
  | .sltReg => 0xcd
  | .sleImm => 0xd5
  | .sleReg => 0xdd

def operations : List Op := [.movImm, .movReg, .addImm, .addReg, .subImm, .subReg,
  .load8, .load16, .load32, .store8, .store16, .store32, .load64, .store64, .jump, .eqImm, .eqReg, .ltReg, .callImm, .callReg, .exit, .mulImm, .mulReg, .divImm, .divReg, .modImm, .modReg, .orImm, .orReg, .andImm, .andReg, .xorImm, .xorReg, .lshImm, .lshReg, .rshImm, .rshReg, .arshImm, .arshReg, .gtImm, .gtReg, .geImm, .geReg, .setImm, .setReg, .neImm, .neReg, .sgtImm, .sgtReg, .sgeImm, .sgeReg, .ltImm, .leImm, .leReg, .sltImm, .sltReg, .sleImm, .sleReg]

def Op.label : Op → String
  | .movImm => "mov64_imm" | .movReg => "mov64_reg"
  | .addImm => "add64_imm" | .addReg => "add64_reg"
  | .subImm => "sub64_imm" | .subReg => "sub64_reg"
  | .load64 => "ldxdw" | .store64 => "stxdw"
  | .load8 => "ldxb" | .load16 => "ldxh" | .load32 => "ldxw"
  | .store8 => "stxb" | .store16 => "stxh" | .store32 => "stxw"
  | .jump => "ja" | .eqImm => "jeq_imm" | .eqReg => "jeq_reg"
  | .ltReg => "jlt_reg" | .callImm => "call_imm" | .callReg => "callx" | .exit => "exit"

  | .mulImm => "mul64_imm"
  | .mulReg => "mul64_reg"
  | .divImm => "div64_imm"
  | .divReg => "div64_reg"
  | .modImm => "mod64_imm"
  | .modReg => "mod64_reg"
  | .orImm => "or64_imm"
  | .orReg => "or64_reg"
  | .andImm => "and64_imm"
  | .andReg => "and64_reg"
  | .xorImm => "xor64_imm"
  | .xorReg => "xor64_reg"
  | .lshImm => "lsh64_imm"
  | .lshReg => "lsh64_reg"
  | .rshImm => "rsh64_imm"
  | .rshReg => "rsh64_reg"
  | .arshImm => "arsh64_imm"
  | .arshReg => "arsh64_reg"
  | .gtImm => "jgt_imm"
  | .gtReg => "jgt_reg"
  | .geImm => "jge_imm"
  | .geReg => "jge_reg"
  | .setImm => "jset_imm"
  | .setReg => "jset_reg"
  | .neImm => "jne_imm"
  | .neReg => "jne_reg"
  | .sgtImm => "jsgt_imm"
  | .sgtReg => "jsgt_reg"
  | .sgeImm => "jsge_imm"
  | .sgeReg => "jsge_reg"
  | .ltImm => "jlt_imm"
  | .leImm => "jle_imm"
  | .leReg => "jle_reg"
  | .sltImm => "jslt_imm"
  | .sltReg => "jslt_reg"
  | .sleImm => "jsle_imm"
  | .sleReg => "jsle_reg"

instance : FromJson Op where
  fromJson? j := do
    let name ← j.getStr?
    match operations.find? (·.label == name) with
    | some op => return op
    | none => throw s!"unsupported opcode: {name}"

structure Instruction where
  op : Op
  dst : Nat := 0
  src : Nat := 0
  offset : Int := 0
  imm : Int := 0
  deriving BEq, Repr, FromJson, Inhabited

def signed (n bits : Nat) : Int :=
  if n < 2^(bits-1) then n else (n : Int) - (2^bits : Nat)

def word (b : ByteArray) (start count : Nat) : Nat :=
  (List.range count).foldl (fun n i => n + b[start+i]!.toNat * 2^(8*i)) 0

def decodeAt (b : ByteArray) (pc : Nat) : Except String Instruction := do
  let start := pc * 8
  unless start + 8 ≤ b.size do throw s!"truncated instruction start pc {pc}"
  let opcode := b[start]!.toNat
  let some op := operations.find? (·.byte == opcode)
    | throw s!"unsupported opcode {opcode} start pc {pc}"
  return ⟨op, b[start+1]!.toNat % 16, b[start+1]!.toNat / 16,
    signed (word b (start+2) 2) 16, signed (word b (start+4) 4) 32⟩

def Op.branch : Op → Bool
  | .jump | .eqImm | .eqReg | .ltReg | .gtImm | .gtReg | .geImm | .geReg | .setImm | .setReg | .neImm | .neReg | .sgtImm | .sgtReg | .sgeImm | .sgeReg | .ltImm | .leImm | .leReg | .sltImm | .sltReg | .sleImm | .sleReg => true
  | _ => false

def Op.writesRegister : Op → Bool
  | .movImm | .movReg | .addImm | .addReg | .subImm | .subReg | .load8 | .load16 | .load32 | .load64 | .mulImm | .mulReg | .divImm | .divReg | .modImm | .modReg | .orImm | .orReg | .andImm | .andReg | .xorImm | .xorReg | .lshImm | .lshReg | .rshImm | .rshReg | .arshImm | .arshReg => true
  | _ => false

def validate (xs : Array Instruction) : Except String Unit := do
  unless xs.size > 0 && xs.size ≤ 4096 do throw "program requires 1..4096 instructions"
  for pc in [:xs.size] do
    let i := xs[pc]!
    unless i.dst ≤ 10 && i.src ≤ 10 do throw s!"invalid register start pc {pc}"
    if i.op.writesRegister && i.dst == 10 then throw s!"r10 is read-only start pc {pc}"
    unless -32768 ≤ i.offset && i.offset ≤ 32767 &&
        -2147483648 ≤ i.imm && i.imm ≤ 2147483647 do throw s!"operand out of range start pc {pc}"
    let canonical : Bool := match i.op with
      | .movImm | .addImm | .subImm => i.src == 0 && i.offset == 0
      | .movReg | .addReg | .subReg => i.imm == 0 && i.offset == 0
      | .load8 | .load16 | .load32 | .store8 | .store16 | .store32 | .load64 | .store64 => i.imm == 0
      | .jump => i.dst == 0 && i.src == 0 && i.imm == 0
      | .eqImm => i.src == 0
      | .eqReg | .ltReg => i.imm == 0
      | .mulImm => i.src == 0 && i.offset == 0
      | .mulReg => i.imm == 0 && i.offset == 0
      | .divImm => i.src == 0 && i.offset == 0
      | .divReg => i.imm == 0 && i.offset == 0
      | .modImm => i.src == 0 && i.offset == 0
      | .modReg => i.imm == 0 && i.offset == 0
      | .orImm => i.src == 0 && i.offset == 0
      | .orReg => i.imm == 0 && i.offset == 0
      | .andImm => i.src == 0 && i.offset == 0
      | .andReg => i.imm == 0 && i.offset == 0
      | .xorImm => i.src == 0 && i.offset == 0
      | .xorReg => i.imm == 0 && i.offset == 0
      | .lshImm => i.src == 0 && i.offset == 0
      | .lshReg => i.imm == 0 && i.offset == 0
      | .rshImm => i.src == 0 && i.offset == 0
      | .rshReg => i.imm == 0 && i.offset == 0
      | .arshImm => i.src == 0 && i.offset == 0
      | .arshReg => i.imm == 0 && i.offset == 0
      | .gtImm => i.src == 0
      | .gtReg => i.imm == 0
      | .geImm => i.src == 0
      | .geReg => i.imm == 0
      | .setImm => i.src == 0
      | .setReg => i.imm == 0
      | .neImm => i.src == 0
      | .neReg => i.imm == 0
      | .sgtImm => i.src == 0
      | .sgtReg => i.imm == 0
      | .sgeImm => i.src == 0
      | .sgeReg => i.imm == 0
      | .ltImm => i.src == 0
      | .leImm => i.src == 0
      | .leReg => i.imm == 0
      | .sltImm => i.src == 0
      | .sltReg => i.imm == 0
      | .sleImm => i.src == 0
      | .sleReg => i.imm == 0
      -- V3 src=1 identifies an internal PC-relative call. Syscalls (src=0)
      -- remain unsupported. V3 callx takes its register from the dst nibble.
      | .callImm => i.dst == 0 && i.src == 1 && i.offset == 0
      | .callReg => i.dst < 10 && i.src == 0 && i.offset == 0 && i.imm == 0
      | .exit => i.dst == 0 && i.src == 0 && i.offset == 0 && i.imm == 0
    unless canonical do throw s!"noncanonical operands start pc {pc}"
    if (i.op == .divImm || i.op == .modImm) && i.imm == 0 then
      throw s!"zero immediate divisor start pc {pc}"
    if (i.op == .lshImm || i.op == .rshImm || i.op == .arshImm) &&
        !(0 ≤ i.imm && i.imm < 64) then
      throw s!"immediate shift requires 0..63 start pc {pc}"
    if i.op.branch then
      let target := (pc : Int) + 1 + i.offset
      unless 0 ≤ target && target < xs.size do throw s!"branch outside program start pc {pc}"
    if i.op == .callImm then
      let target := (pc : Int) + 1 + i.imm
      unless 0 ≤ target && target < xs.size do throw s!"call outside program start pc {pc}"
  unless xs[xs.size-1]!.op == .exit do throw "program must end with exit"

def decode (b : ByteArray) : Except String (Array Instruction) := do
  unless b.size % 8 == 0 && b.size ≤ 32768 do throw "invalid bytecode length"
  let xs ← (List.range (b.size / 8)).toArray.mapM (decodeAt b)
  validate xs
  return xs

def encodeWord (n : Int) (size : Nat) : Array UInt8 :=
  let value := (n % (2^(8*size) : Nat)).toNat
  (List.range size).toArray.map (fun i => ((value / 2^(8*i)) % 256).toUInt8)

def assemble (xs : Array Instruction) : Except String ByteArray := do
  validate xs
  return ByteArray.mk (xs.foldl (fun bytes i => bytes ++
    #[i.op.byte.toUInt8, (i.dst + i.src * 16).toUInt8] ++
    encodeWord i.offset 2 ++ encodeWord i.imm 4) #[])
end Engine
