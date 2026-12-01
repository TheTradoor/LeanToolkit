import LeanSVM
open LeanSVM
namespace CpiModel
inductive Fault where
  | privilegeEscalation
  deriving Repr, DecidableEq
private def eqKey (mem : UInt64 → UInt8) (a b : UInt64) : Bool :=
  (List.range 32).all (fun i => mem (a + i.toUInt64) == mem (b + i.toUInt64))
private def isProgram (mem : UInt64 → UInt8) (ptr : UInt64) : Bool :=
  (List.range 32).all (fun i => mem (ptr + i.toUInt64) == 10)

-- Independent bounded callee specification. It does not run Callee.entrypoint or read expected outcomes.
-- Faults bypass the program return-code channel and abort the native transaction.
def handle (caller target : UInt64) (mem : UInt64 → UInt8)
    (inv : CpiInvocation) : Except Fault (UInt64 × (UInt64 → UInt8)) := do
  let invalid : UInt64 := (2 : UInt64) <<< 32
  if inv.seedsPtr != 0 || inv.seedsLen != 0 || inv.metasLen != 2 || inv.infos.length != 2 ||
     inv.dataLen != 9 || !isProgram mem inv.progKeyPtr then return (invalid, mem)
  let targetKey := memReadU64 mem inv.metasPtr
  let callerKey := memReadU64 mem (inv.metasPtr + 16)
  if !eqKey mem targetKey (target + 8) || !eqKey mem callerKey (caller + 8) then return (invalid, mem)
  let writable := mem (inv.metasPtr + 8) != 0
  let signer := mem (inv.metasPtr + 25) != 0
  if (writable && mem (target + 2) == 0) || (signer && mem (caller + 1) == 0) then
    throw .privilegeEscalation
  if !isProgram mem (target + 40) then return ((7 : UInt64) <<< 32, mem)
  if !writable then return ((4 : UInt64) <<< 32, mem)
  if memReadU64 mem (target + 80) < 40 then return ((5 : UInt64) <<< 32, mem)
  if !signer then return ((8 : UInt64) <<< 32, mem)
  if !eqKey mem (target + 88) (caller + 8) then return (invalid, mem)
  let op := mem inv.dataPtr
  if op > 7 then return ((3 : UInt64) <<< 32, mem)
  if op == 1 then return (invalid, mem)
  let amount := memReadU64 mem (inv.dataPtr + 1)
  let count := memReadU64 mem (target + 120)
  if count.toNat + amount.toNat > 18446744073709551615 then return ((24 : UInt64) <<< 32, mem)
  let after := memWriteU64 mem (target + 120) (count + amount)
  if op == 2 then return (invalid, after)
  return (0, after)
end CpiModel
