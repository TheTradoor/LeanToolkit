import Engine.Bytecode

namespace Engine
def inputBase : UInt64 := 0x400000000
def initialRegisters : Array UInt64 := (Array.replicate 11 0).set! 1 inputBase |>.set! 10 0x200001000

inductive Fault where
  | budget | programCounter | readAccess | writeAccess
  deriving BEq, DecidableEq, Repr

def Fault.label : Fault → String
  | .budget => "instruction_budget_exhausted" | .programCounter => "invalid_program_counter"
  | .readAccess => "read_access_violation" | .writeAccess => "write_access_violation"

inductive Outcome where
  | returned (code : UInt64)
  | fault (kind : Fault)
  deriving BEq, DecidableEq, Repr

structure State where
  pc : Nat := 0
  registers : Array UInt64 := initialRegisters
  memory : ByteArray
  steps : Nat := 0

structure Trace where
  pc : Nat
  opcode : String
  registers : Array Nat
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

def memoryOffset (memory : ByteArray) (p : UInt64) : Option Nat :=
  if p.toNat ≥ inputBase.toNat && p.toNat - inputBase.toNat + 8 ≤ memory.size then
    some (p.toNat - inputBase.toNat)
  else none

inductive Step where
  | next (s : State)
  | halt (outcome : Outcome) (s : State)

def step (i : Instruction) (writable : Bool) (before : State) : Step := Id.run do
  let s := { before with steps := before.steps + 1 }
  let dst := s.registers[i.dst]!
  let src := s.registers[i.src]!
  let set (v : UInt64) := Step.next { s with pc := s.pc + 1, registers := s.registers.set! i.dst v }
  let jump (take : Bool) := Step.next { s with pc :=
    if take then ((s.pc : Int) + 1 + i.offset).toNat else s.pc + 1 }
  match i.op with
  | .exit => return .halt (.returned s.registers[0]!) s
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
  | .load64 =>
    match memoryOffset s.memory (address src i.offset) with
    | none => return .halt (.fault .readAccess) s
    | some offset => return set (read64 s.memory offset)
  | .store64 =>
    match memoryOffset s.memory (address dst i.offset) with
    | none => return .halt (.fault .writeAccess) s
    | some offset =>
      if !writable then return .halt (.fault .writeAccess) s
      return .next { s with pc := s.pc + 1, memory := write64 s.memory offset src }

def runLoop (program : Array Instruction) (writable : Bool) (traceLimit : Nat)
    (fuel : Nat) (s : State) (trace : Array Trace) : Execution :=
  match fuel with
  | 0 => ⟨.fault .budget, s, trace⟩
  | remaining + 1 =>
    match program[s.pc]? with
    | none => ⟨.fault .programCounter, s, trace⟩
    | some i =>
      let trace' := if trace.size < traceLimit then
        trace.push ⟨s.pc, i.op.label, s.registers.map UInt64.toNat⟩ else trace
      match step i writable s with
      | .halt outcome after => ⟨outcome, after, trace'⟩
      | .next after => runLoop program writable traceLimit remaining after trace'

def execute (bytecode : ByteArray) (memory : ByteArray) (writable : Bool)
    (fuel : Nat) (traceLimit : Nat := 64) : Except String Execution := do
  unless memory.size ≤ 65536 && fuel > 0 && fuel ≤ 100000 && traceLimit ≤ 256 do
    throw "input exceeds memory, instruction-budget or trace limits"
  let program ← decode bytecode
  return runLoop program writable traceLimit fuel { memory := memory } #[]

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
