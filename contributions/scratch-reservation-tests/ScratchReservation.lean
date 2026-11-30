import LeanSVM.Compiler.RegAlloc

open LeanSVM.Compiler LeanSVM.SBPF

-- Five arguments remain live across the operation under test. In the unrestricted
-- pool the fifth occupies r5, exposing overlap with CodeGen's second-operand scratch.
def pressure (operation : Nat) : Func := {
  name := "scratchReservation"
  isEntry := false
  params := #[0, 1, 2, 3, 4]
  blocks := #[{
    id := 0
    stmts := #[.constImm 5 0xffffffff] ++
      (match operation with
       | 0 => #[.binOp .and64 6 4 5]
       | 1 => #[.cmp .eq 6 4 5]
       | 2 => #[.store .b8 4 0 5, .binOp .add64 6 3 4]
       | 3 => #[.binOp .and64 6 5 4]
       | _ => #[.binOp .add64 6 3 4]) ++
      #[.binOp .add64 7 0 1, .binOp .add64 8 2 3,
        .binOp .add64 9 7 8, .binOp .add64 10 9 6]
    term := .ret 10 }]
}

def branchPressure : Func := {
  name := "branchScratch"
  isEntry := false
  params := #[0, 1, 2, 3, 4]
  blocks := #[
    { id := 0
      stmts := #[.constImm 5 0xffffffff]
      term := .brCmp .eq 4 5 1 #[] 2 #[] },
    { id := 1
      stmts := #[.binOp .add64 6 0 1, .binOp .add64 7 2 3,
                 .binOp .add64 8 6 7, .binOp .add64 9 8 4]
      term := .ret 9 },
    { id := 2
      stmts := #[.binOp .add64 10 0 1, .binOp .add64 11 2 3,
                 .binOp .add64 12 10 11, .binOp .sub64 13 12 4]
      term := .ret 13 }]
}

def check (condition : Bool) (message : String) : IO Unit :=
  unless condition do throw (IO.userError message)

def checkAllocation (label : String) (f : Func) (scratch : Bool) : IO Unit := do
  let alloc := allocateRegisters f
  check (alloc.usesScratch == scratch) s!"{label}: incorrect scratch reservation"
  check (alloc.spillCount == 0) s!"{label}: unexpected spill"
  check (alloc.locs.get? 5 == some (.imm 0xffffffff)) s!"{label}: constant lost rematerialization"
  if scratch then
    check (!alloc.locs.toList.any (fun (_, loc) => loc == .reg .r5))
      s!"{label}: live allocation overlaps scratch r5"
  else
    check (alloc.locs.get? 4 == some (.reg .r5)) s!"{label}: unnecessarily lost r5"
  IO.println s!"PASS {label}"

def main : IO Unit := do
  checkAllocation "binary RHS" (pressure 0) true
  checkAllocation "comparison RHS" (pressure 1) true
  checkAllocation "store value" (pressure 2) true
  checkAllocation "branch RHS" branchPressure true
  checkAllocation "first-operand-only constant" (pressure 3) false
  checkAllocation "unused constant" (pressure 4) false
