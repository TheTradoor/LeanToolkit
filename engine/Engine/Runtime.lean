import Engine.Bytecode

namespace Engine
def inputBase : UInt64 := 0x400000000
def codeBase : UInt64 := 0x100000000
def stackBase : UInt64 := 0x200000000
def frameSize : Nat := 4096
def maxCallDepth : Nat := 64
def stackSize : Nat := frameSize * maxCallDepth
def initialRegisters : Array UInt64 := (Array.replicate 11 0).set! 1 inputBase
  |>.set! 10 (stackBase + frameSize.toUInt64)

inductive Fault where
  | budget | programCounter | readAccess | writeAccess | callDepth | callTarget | divideByZero
  deriving BEq, DecidableEq, Repr

def Fault.label : Fault → String
  | .divideByZero => "division_by_zero"
  | .budget => "instruction_budget_exhausted" | .programCounter => "invalid_program_counter"
  | .readAccess => "read_access_violation" | .writeAccess => "write_access_violation"
  | .callDepth => "call_depth_exceeded" | .callTarget => "call_outside_text_segment"

inductive Outcome where
  | returned (code : UInt64)
  | fault (kind : Fault)
  deriving BEq, DecidableEq, Repr

structure CallFrame where
  returnPc : Nat
  savedR6 : UInt64
  savedR7 : UInt64
  savedR8 : UInt64
  savedR9 : UInt64
  framePointer : UInt64

structure State where
  pc : Nat := 0
  registers : Array UInt64 := initialRegisters
  memory : ByteArray
  rodata : ByteArray := ByteArray.empty
  stack : ByteArray := ByteArray.mk (Array.replicate stackSize 0)
  frames : Array CallFrame := #[]
  steps : Nat := 0

structure Trace where
  pc : Nat
  opcode : String
  registers : Array Nat
  call_depth : Nat
  deriving Lean.ToJson

structure Execution where
  outcome : Outcome
  state : State
  trace : Array Trace

def read64 (b : ByteArray) (offset : Nat) : UInt64 := (word b offset 8).toUInt64

def write64 (b : ByteArray) (offset : Nat) (value : UInt64) : ByteArray :=
  (List.range 8).foldl (fun bytes i => bytes.set! (offset+i) (value >>> (8*i).toUInt64).toUInt8) b

def asU64 (n : Int) : UInt64 := (n % (18446744073709551616 : Int)).toNat.toUInt64

def address (base : UInt64) (offset : Int) : UInt64 := base + asU64 offset

/-- Width-aware bounds use unbounded Nat arithmetic; an access never wraps
or crosses a region boundary. Loads are little endian and zero extended. -/
def regionOffset (base : UInt64) (size : Nat) (p : UInt64) (width : Nat := 8) : Option Nat :=
  if p.toNat ≥ base.toNat && p.toNat - base.toNat + width ≤ size then
    some (p.toNat - base.toNat)
  else none

def memoryOffset (memory : ByteArray) (p : UInt64) : Option Nat :=
  regionOffset inputBase memory.size p

def load (s : State) (p : UInt64) (width : Nat := 8) : Option UInt64 := do
  if let some offset := regionOffset 0 s.rodata.size p width then
    return (word s.rodata offset width).toUInt64
  if let some offset := regionOffset stackBase s.stack.size p width then
    return (word s.stack offset width).toUInt64
  let offset ← regionOffset inputBase s.memory.size p width
  return (word s.memory offset width).toUInt64

def writeBytes (b : ByteArray) (offset : Nat) (value : UInt64) (width : Nat) : ByteArray :=
  (List.range width).foldl (fun bytes i => bytes.set! (offset+i) (value >>> (8*i).toUInt64).toUInt8) b

def store (s : State) (p value : UInt64) (writable : Bool) (width : Nat := 8) : Option State := do
  if let some offset := regionOffset stackBase s.stack.size p width then
    return { s with stack := writeBytes s.stack offset value width }
  let offset ← regionOffset inputBase s.memory.size p width
  if !writable then none else some { s with memory := writeBytes s.memory offset value width }

inductive Step where
  | next (s : State)
  | halt (outcome : Outcome) (s : State)

/-- Save the caller before checking depth, matching the pinned V3 interpreter's
fault ordering. The entry frame counts toward the limit; at most 63 calls run. -/
def enterCall (s : State) (target programSize : Nat) : Step :=
  let frame : CallFrame := ⟨s.pc + 1, s.registers[6]!, s.registers[7]!,
    s.registers[8]!, s.registers[9]!, s.registers[10]!⟩
  let saved := { s with frames := s.frames.push frame }
  if saved.frames.size ≥ maxCallDepth then .halt (.fault .callDepth) saved else
    let registers := saved.registers.set! 10 (frame.framePointer + frameSize.toUInt64)
    let entered := { saved with registers := registers }
    if target ≥ programSize then .halt (.fault .callTarget) entered
    else .next { entered with pc := target }

def leaveCall (s : State) : Step :=
  match s.frames.back? with
  | none => .halt (.returned s.registers[0]!) s
  | some frame =>
    let registers := s.registers.set! 6 frame.savedR6 |>.set! 7 frame.savedR7
      |>.set! 8 frame.savedR8 |>.set! 9 frame.savedR9 |>.set! 10 frame.framePointer
    .next { s with pc := frame.returnPc, frames := s.frames.pop, registers := registers }

/-- Two's-complement interpretation for signed comparisons and arithmetic shifts. -/
def asSigned (v : UInt64) : Int := signed v.toNat 64

def arithmeticShift (v amount : UInt64) : UInt64 :=
  asU64 (asSigned v / (2 ^ (amount.toNat % 64) : Nat))

def step (i : Instruction) (programSize : Nat) (writable : Bool) (before : State) : Step := Id.run do
  let s := { before with steps := before.steps + 1 }
  let dst := s.registers[i.dst]!
  let src := s.registers[i.src]!
  let set (v : UInt64) := Step.next { s with pc := s.pc + 1, registers := s.registers.set! i.dst v }
  let jump (take : Bool) := Step.next { s with pc :=
    if take then ((s.pc : Int) + 1 + i.offset).toNat else s.pc + 1 }
  match i.op with
  | .exit => return leaveCall s
  | .callImm => return enterCall s ((s.pc : Int) + 1 + i.imm).toNat programSize
  | .callReg =>
    -- Pinned V3 semantics subtract the text base with u64 wrapping and divide
    -- by eight. Low address bits are discarded, not an alignment fault.
    return enterCall s ((dst - codeBase).toNat / 8) programSize
  | .movImm => return set (asU64 i.imm)
  | .movReg => return set src
  | .addImm => return set (dst + (asU64 i.imm))
  | .addReg => return set (dst + src)
  | .subImm => return set (dst - (asU64 i.imm))
  | .subReg => return set (dst - src)
  | .jump => return jump true
  | .eqImm => return jump (dst == (asU64 i.imm))
  | .eqReg => return jump (dst == src)
  | .ltReg => return jump (dst < src)
  | .mulImm => return set (dst * (asU64 i.imm))
  | .mulReg => return set (dst * src)
  | .divImm =>
    if (asU64 i.imm) == 0 then return .halt (.fault .divideByZero) s
    else return set (dst / (asU64 i.imm))
  | .divReg =>
    if src == 0 then return .halt (.fault .divideByZero) s
    else return set (dst / src)
  | .modImm =>
    if (asU64 i.imm) == 0 then return .halt (.fault .divideByZero) s
    else return set (dst % (asU64 i.imm))
  | .modReg =>
    if src == 0 then return .halt (.fault .divideByZero) s
    else return set (dst % src)
  | .orImm => return set (dst ||| (asU64 i.imm))
  | .orReg => return set (dst ||| src)
  | .andImm => return set (dst &&& (asU64 i.imm))
  | .andReg => return set (dst &&& src)
  | .xorImm => return set (dst ^^^ (asU64 i.imm))
  | .xorReg => return set (dst ^^^ src)
  | .lshImm => return set (dst <<< ((asU64 i.imm) % 64))
  | .lshReg => return set (dst <<< (src % 64))
  | .rshImm => return set (dst >>> ((asU64 i.imm) % 64))
  | .rshReg => return set (dst >>> (src % 64))
  | .arshImm => return set (arithmeticShift dst (asU64 i.imm))
  | .arshReg => return set (arithmeticShift dst src)
  | .gtImm => return jump (dst > (asU64 i.imm))
  | .gtReg => return jump (dst > src)
  | .geImm => return jump (dst ≥ (asU64 i.imm))
  | .geReg => return jump (dst ≥ src)
  | .setImm => return jump ((dst &&& (asU64 i.imm)) != 0)
  | .setReg => return jump ((dst &&& src) != 0)
  | .neImm => return jump (dst != (asU64 i.imm))
  | .neReg => return jump (dst != src)
  | .sgtImm => return jump (asSigned dst > i.imm)
  | .sgtReg => return jump (asSigned dst > asSigned src)
  | .sgeImm => return jump (asSigned dst ≥ i.imm)
  | .sgeReg => return jump (asSigned dst ≥ asSigned src)
  | .ltImm => return jump (dst < (asU64 i.imm))
  | .leImm => return jump (dst ≤ (asU64 i.imm))
  | .leReg => return jump (dst ≤ src)
  | .sltImm => return jump (asSigned dst < i.imm)
  | .sltReg => return jump (asSigned dst < asSigned src)
  | .sleImm => return jump (asSigned dst ≤ i.imm)
  | .sleReg => return jump (asSigned dst ≤ asSigned src)
  | .load8 | .load16 | .load32 | .load64 =>
    let width := match i.op with | .load8 => 1 | .load16 => 2 | .load32 => 4 | _ => 8
    match load s (address src i.offset) width with
    | none => return .halt (.fault .readAccess) s
    | some value => return set value
  | .store8 | .store16 | .store32 | .store64 =>
    let width := match i.op with | .store8 => 1 | .store16 => 2 | .store32 => 4 | _ => 8
    match store s (address dst i.offset) src writable width with
    | none => return .halt (.fault .writeAccess) s
    | some after => return .next { after with pc := s.pc + 1 }

def runLoop (program : Array Instruction) (writable : Bool) (traceLimit : Nat)
    (fuel : Nat) (s : State) (trace : Array Trace) : Execution :=
  match fuel with
  | 0 => ⟨.fault .budget, s, trace⟩
  | remaining + 1 =>
    match program[s.pc]? with
    | none => ⟨.fault .programCounter, s, trace⟩
    | some i =>
      let trace' := if trace.size < traceLimit then
        trace.push ⟨s.pc, i.op.label, s.registers.map UInt64.toNat, s.frames.size⟩ else trace
      match step i program.size writable s with
      | .halt outcome after => ⟨outcome, after, trace'⟩
      | .next after => runLoop program writable traceLimit remaining after trace'

def execute (bytecode : ByteArray) (memory : ByteArray) (writable : Bool)
    (fuel : Nat) (traceLimit : Nat := 64) (entryPc : Nat := 0) (rodata : ByteArray := ByteArray.empty) : Except String Execution := do
  unless memory.size ≤ 65536 && rodata.size ≤ 65536 && fuel > 0 && fuel ≤ 100000 && traceLimit ≤ 256 do
    throw "input exceeds memory, instruction-budget or trace limits"
  let program ← decode bytecode
  unless entryPc < program.size do throw "entrypoint is outside bytecode"
  return runLoop program writable traceLimit fuel { memory := memory, pc := entryPc, rodata := rodata } #[]

/-- Commit policy for this sandbox session. This is not an Agave transaction proof. -/
def commit (before : ByteArray) (result : Execution) : ByteArray :=
  match result.outcome with
  | .returned 0 => result.state.memory
  | _ => before

theorem commit_fault (before : ByteArray) (result : Execution) (f : Fault)
    (h : result.outcome = .fault f) : commit before result = before := by
  simp [commit, h]

theorem commit_nonzero (before : ByteArray) (result : Execution) (code : UInt64)
    (h : result.outcome = .returned code) (hn : code ≠ 0) : commit before result = before := by
  simp [commit, h, hn]

theorem commit_success (before : ByteArray) (result : Execution)
    (h : result.outcome = .returned 0) : commit before result = result.state.memory := by
  simp [commit, h]
end Engine
