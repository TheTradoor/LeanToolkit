> Superseded by upstream `1a7b89d`. Do not submit this historical compiler fix.
> The six failures are resolved upstream; the replacement contribution is
> [focused allocator regression coverage](../scratch-reservation-tests/PR.md).

# Reserve r5 when rematerializing constants

A function with no spills can still need the code generator's r5 scratch
register. `allocateRegisters` currently retains r5 in its allocation pool when
the first allocation pass reports zero spills, even if `collectRematConsts`
produced constants. A later `loadVReg` can overwrite a live value in r5 while
materializing an operand.

Reserve r5 whenever the function has rematerialized constants, using the existing
second allocation pass. Functions without constants or spills retain the full
register pool. This is a conservative correction: some constants may not require
r5 at their use sites. A future instruction-aware scratch allocator could recover
that capacity; this change does not attempt one.

The included regression has five live arguments and a rematerialized mask.
Before this change, argument 4 occupies r5 and the allocator reports no scratch
reservation. Afterward, no live allocation overlaps r5, the mask stays
rematerialized, and the case still needs no spills. A constant-free control
checks that argument 4 can continue using r5.

## Reproduce the allocator regression

Base: `5e12d4a00f62edc2f6d0b8d72b154fc786dd64b7`, Lean 4.36.0.
In a clean upstream checkout, copy `RegAllocScratch.lean` to
`tests/RegAllocScratch.lean`, then run:

```sh
lake build LeanSVM
lake env lean --run tests/RegAllocScratch.lean
```

The unpatched command exits 1 with `rematerialization did not reserve scratch`.
Apply the RegAlloc change and repeat: the command exits 0. Alternatively, apply
`upstream.patch` to a clean checkout; it includes both the fix and test.

## Compiled execution evidence

Lean SVM Check's corpus at the same revision reproduces six wide-arithmetic
execution discrepancies before the fix, and none after it: 765/771 becomes
771/771. Both sides include the same separate memcmp model correction and use
identical fixture bytes and runtime executable. The compiler patch is the only
compiler change between those paired runs.

```sh
python3 scripts/check_compiler_patch.py --output evidence/reproduce-scratch
python3 scripts/compiler_impact.py evidence/reproduce-scratch
```

For the recorded 771 paired cases, CU usage increases in 0 cases, stays unchanged
in 704, and decreases by 1 in 67. Arithmetic binary size falls from 2,232 to
2,224 bytes; memcmp remains 1,440 bytes. The ceiling probe falls from 2,200 to
2,192 bytes, but is compile-only and has no execution result.

All eight upstream example runtime tests pass with the patch. Separately recorded
before/after example logs show AMM, Lending, DutchAuction, and BondingCurve each
shrinking by 8 bytes. BondingCurve buy and sell each use 1 fewer CU; other recorded
operations are unchanged. Rust comparison benchmarks were explicitly skipped.
These measurements cover this corpus and example set, not all programs. Reserving
one register can increase pressure elsewhere.

`impact.json` is regenerated from the recorded corpus by `compiler_impact.py`.
The script checks fixture and binary hashes, sizes, paired IDs, and unchanged
model/reference outcomes before reporting deltas. The fixture author and the
runtime environment remain part of the trust boundary. These tests do not
establish formal binary refinement.

## Submission state

Prepared locally against the pinned upstream commit; not submitted upstream.
The private toolkit stores the complete execution evidence under
`evidence/compiler-patch-latest/` and the unpatched example log under
`evidence/latest-5e12d4a/upstream-examples.log`.
