import CpiModel
open LeanSVM

/-! A bounded native adapter with a real fault channel. It lifts the pinned
upstream memory operations but owns the invocation boundary. No sentinel exit
codes or post-execution inference from fixture opcodes are used. -/
namespace CpiNative
inductive Failure where
  | program (code : UInt64)
  | runtime (fault : CpiModel.Fault)
  deriving Repr

structure Context where
  caller : UInt64
  target : UInt64

abbrev M (α : Type) := Context → SvmState → Except Failure (α × SvmState)
instance : Monad M where
  pure a := fun _ s => .ok (a, s)
  bind m f := fun c s => do
    let (a, s') ← m c s
    f a c s'

def lift (m : SolanaM α) : M α := fun _ s =>
  match m s with
  | .ok a s' => .ok (a, s')
  | .err code _ => .error (.program code)

def require (condition : Bool) (code : UInt64) : M Unit :=
  lift (SolanaM.require condition code)
def parse3 (p : Ptr) := lift (Input.parse3 p)
def loadU8 (p : Ptr) := lift (LeanSVM.loadU8 p)
def loadU64 (p : Ptr) (offset : UInt64) := lift (LeanSVM.loadU64 p offset)
def pubkeyEq (a b : Ptr) := lift (LeanSVM.pubkeyEq a b)
def isWritable (a : AccountView) := lift (AccountView.isWritable a)
def isSigner (a : AccountView) := lift (AccountView.isSigner a)
def isExecutable (a : AccountView) := lift (AccountView.isExecutable a)
def dataLen (a : AccountView) := lift (AccountView.dataLen a)
def readDataU64 (a : AccountView) (offset : UInt64) := lift (AccountView.readDataU64 a offset)
def writeDataU64 (a : AccountView) (offset value : UInt64) := lift (AccountView.writeDataU64 a offset value)
def checkedAdd64 (a b : UInt64) := lift (LeanSVM.checkedAdd64 a b)
def stackAlloc (n : UInt64) := lift (LeanSVM.stackAlloc n)
def writeMeta (p : Ptr) (a : AccountView) (writable signer : UInt8) :=
  lift (CPI.writeMeta p a writable signer)
def writeAccountInfo (p : Ptr) (a : AccountView) := lift (CPI.writeAccountInfo p a)
def writeInstruction (p key metas : Ptr) (count : UInt64) (data : Ptr) (size : UInt64) :=
  lift (CPI.writeInstruction p key metas count data size)

def invoke (ix infos count seeds seedCount : UInt64) : M UInt64 := fun c s => do
  if ix == 0 || (count != 0 && infos == 0) || count > 255 then return (1, s)
  let inv := decodeCpiInvocation s.mem ix infos count seeds seedCount
  let (code, proposed) ← (CpiModel.handle c.caller c.target s.mem inv).mapError Failure.runtime
  if code != 0 then return (code, s)
  return (0, { s with mem := fun a =>
    if cpiAddrWritable proposed inv.infos a then proposed a else s.mem a })
end CpiNative
