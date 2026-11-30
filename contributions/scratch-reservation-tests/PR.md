# Add allocation regressions for selective r5 reservation

The scratch-register fix in `1a7b89d` should retain coverage at the allocator
boundary. This test keeps five function arguments live across operations that
can materialize an operand into r5, then checks that no live allocation overlaps
that scratch register. It also checks that a constant used only as the first
operand, or never used, does not unnecessarily remove r5 from the allocation pool.

Cases cover binary RHS, comparison RHS, store values, branch RHS, first-operand-
only constants, and unused constants. They exercise `allocateRegisters` on IR
functions rather than duplicating `funcUsesScratchR5`'s implementation. All cases
retain constant rematerialization and require zero spills.

```sh
lake build LeanSVM
lake env lean --run tests/ScratchReservation.lean
```

Copy the included file into `tests/` in an upstream checkout. At `5e12d4a`, the
suite exits 1 on `binary RHS: incorrect scratch reservation`. At `1a7b89d`, all
six cases pass. The surrounding Lean SVM Check execution corpus independently
passes 771 corrected-model cases and eight upstream runtime examples on the
new commit without a local compiler patch.

This patch adds a regression test only. The old compiler proposal is superseded.
The test covers allocator behavior, not universal code-generation correctness.
Prepared for review; not submitted upstream.
