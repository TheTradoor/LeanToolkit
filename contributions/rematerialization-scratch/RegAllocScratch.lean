import LeanSVM.Compiler.RegAlloc

open LeanSVM.Compiler LeanSVM.SBPF

-- The fifth argument remains live while a rematerialized RHS needs r5.
-- The unpatched allocator assigns argument 4 to r5 without reserving scratch.
def pressure (constant : Bool) : Func := {
  name := "scratchRegression"
  isEntry := false
  params := #[0, 1, 2, 3, 4]
  blocks := #[{
    id := 0
    stmts := (if constant then #[.constImm 5 0xffffffff, .binOp .and64 6 4 5]
              else #[.binOp .and64 6 4 3]) ++
             #[.binOp .add64 7 0 1, .binOp .add64 8 2 3,
               .binOp .add64 9 7 8, .binOp .add64 10 9 6]
    term := .ret 10 }]
}

def check (condition : Bool) (message : String) : IO Unit :=
  unless condition do throw (IO.userError message)

def main : IO Unit := do
  let fixed := allocateRegisters (pressure true)
  check fixed.usesScratch "rematerialization did not reserve scratch"
  check (fixed.locs.get? 5 == some (.imm 0xffffffff)) "constant was not rematerialized"
  check (!fixed.locs.toList.any (fun (_, loc) => loc == .reg .r5))
    "a live value overlaps the rematerialization scratch register"
  check (fixed.spillCount == 0) "five live arguments should not require spills"
  let plain := allocateRegisters (pressure false)
  check (!plain.usesScratch && plain.spillCount == 0)
    "a function without constants or spills should retain its full register pool"
  check (plain.locs.get? 4 == some (.reg .r5)) "constant-free fifth argument lost r5"
  IO.println "Register-allocation scratch regression passed."
