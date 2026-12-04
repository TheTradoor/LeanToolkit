import LeanCompiler

/-! An application using only the compiler's public typed language.
No registers, instruction offsets, assembler bytes or engine patches. -/
namespace Records
open LeanCompiler

abbrev E := Expr 9
abbrev S := Stmt 9

private def count : Fin 9 := 0
private def index : Fin 9 := 1
private def total : Fin 9 := 2
private def value : Fin 9 := 3
private def multiplier : Fin 9 := 4
private def divisor : Fin 9 := 5
private def product : Fin 9 := 6
private def result : Fin 9 := 7
private def previous : Fin 9 := 8

private def v (i : Fin 9) : E := .var i
private def c (n : UInt64) : E := .const n
private def binary (op : Binary) (a b : E) : E := .binary op a b
private def field (offset : UInt64) : E :=
  binary .add (binary .add (c 16) (binary .mul (v index) (c 32))) (c offset)
private def rejectIf (op : Comparison) (a b : E) : S :=
  .ite ⟨op, a, b⟩ (.ret (c 1)) .skip

def program : S := block [
  .assign count (.load64 (c 0)),
  rejectIf .gt (v count) (c 16),
  .assign index (c 0),
  .assign total (c 0),
  .repeat 16 (.ite ⟨.lt, v index, v count⟩ (block [
    .assign value (.load64 (field 0)),
    .assign multiplier (.load64 (field 8)),
    .assign divisor (.load64 (field 16)),
    rejectIf .eq (v divisor) (c 0),
    .ite ⟨.ne, v value, c 0⟩
      (rejectIf .gt (v multiplier) (binary .div (c 18446744073709551615) (v value))) .skip,
    .assign product (binary .mul (v value) (v multiplier)),
    .assign result (binary .div (v product) (v divisor)),
    .ite ⟨.ne, binary .mod (v product) (v divisor), c 0⟩
      (.assign result (binary .add (v result) (c 1))) .skip,
    .assign previous (v total),
    .assign total (binary .add (v total) (v result)),
    rejectIf .lt (v total) (v previous),
    .store64 (field 24) (v result),
    .assign index (binary .add (v index) (c 1))]) .skip),
  .store64 (c 8) (v total),
  .ret (c 0)]

end Records
