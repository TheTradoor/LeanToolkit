# Upstream dd409de validation

Pinned source: `dd409de0246dbf6ca132a1c615575f659d00e64c`.
Tested with Lean 4.36.0, Rust 1.95.0 and the pinned LiteSVM 0.11.0 runner.
All external executions target sBPF v0 and one non-signer, program-owned account.

| Check | Result | Evidence |
| --- | --- | --- |
| Built-in corpus, unmodified upstream model | 771 passed, 0 failed | `evidence/upstream-dd409de` |
| Upstream examples and regression groups | 10 passed | `evidence/upstream-dd409de/upstream-examples.log` |
| Exact-size upstream Counter | 19 passed | `evidence/current-dd409de/upstream-counter-exact` |
| Transitive helper errors | 21 passed | `evidence/current-dd409de/error-helpers` |
| Recursive-loop runtime controls | 17 passed | `evidence/current-dd409de/error-loop` |
| Wide floor division | 6 passed | `evidence/current-dd409de/wide-mul-div` |
| Ceiling division | 155 passed | `evidence/current-dd409de/mul-div-ceil` |
| Capped counter | 12 passed | `evidence/current-dd409de/capped-counter` |
| Scratch allocation | 6 passed | `evidence/current-dd409de/allocator.log` |
| Intentionally incorrect expectation | Exactly one expected failure | `evidence/current-dd409de/negative` |

The six external suites total 230 passing fixtures. Ceiling division's 155 cases
are included in that total. The negative control is reported separately.

## Native memcmp model

This revision implements the first differing byte's signed difference in the
upstream source model. The original 771 fixture inputs pass without our memcmp
patch or compiler patch. `--mode baseline` means the model as supplied by the
selected upstream revision; it does not mean that the model is expected to fail.
The harness rejects `fixed` and `both` modes for this revision, rather than
applying an obsolete patch or claiming that an old failure was reproduced.

The previous revision contracts remain unchanged. A fresh historical reference
run still reproduces 198 original-model failures and passes all 771 cases with
the historical model correction. Its evidence is recorded separately in
`evidence/compatibility-29a39bb`; previously recorded results are not rewritten.

## Counter contract

The upstream implementation now requires exactly eight state bytes. The new
`upstream-counter-exact` manifest imports the upstream entrypoint directly and
checks successful operations, overflow, malformed instructions, read-only state,
and rejection of 0, 1, 7, 9, 16 and 64 state bytes. The historical manifest remains
unchanged. This adapter cannot test wrong owners or signer-authorized resets;
its account layout is still the documented single-account non-signer contract.

## Ceiling division execution

The `mul-div-ceil` program invokes `Math.mulDiv64Ceil` and stores the result in
account data. Each fixture is evaluated by native Lean and the compiled binary.
Python arbitrary-precision integers calculate the expectations independently.
Coverage includes zero denominators, zero operands, exact and inexact division,
32-bit boundaries, wide products, quotient overflow, overflow introduced only
by rounding, 128 deterministic samples, malformed input, and canary preservation.

For example, with `M = 2^64 - 1`, `(M-1)^2 / (M-2)` has floor quotient `M` and
remainder `1`. The ceiling is not representable in u64 and must reject with
arithmetic overflow. Failed transactions must preserve the initial account data.
The original built-in ceiling probe remains compilation-only. The separate
155-case external suite supplies the new execution evidence.

## What the loop-join test establishes

A synthetic LCNF continuation targets the exact `.return otherVariable` branch
changed in `3b8be71`. It records one join parameter at `1a7b89d`, then two parameters
at `3b8be71` and `dd409de`. The targeted assertion fails before the change and
passes afterward. The tests also require the retained return value, an empty
active-loop stack, and no outlined helper.

This is a structural compiler regression: the updated join retains both the
constructor tag and payload. It is **not** a source-program runtime counterexample.
The synthetic call has an unused result, a shape ordinary Lean optimization can
eliminate. The 17 executable recursive-loop controls pass at both historical
revisions and do not establish a before/after runtime failure for this branch.
See `evidence/loop-join-structure` for the identical test and per-revision logs.

## Reproduction

```sh
python3 scripts/ceiling_fixtures.py --check
python3 check.py run --mode baseline \
  --revision dd409de0246dbf6ca132a1c615575f659d00e64c \
  --output evidence/new-dd409de --upstream-examples
python3 scripts/check_native_memcmp.py evidence/new-dd409de
python3 scripts/check_current_upstream.py --output evidence/new-external
python3 scripts/check_loop_join.py --output evidence/new-loop-join
```

Each output directory must be new or empty. The aggregate external verifier
recomputes comparisons from recorded model/runtime rows, validates artifact
hashes, regenerates ceiling expectations, and requires consistent execution
settings. The suite can be rechecked with `--verify-existing`.

The upstream runner executes eight examples plus security and compiler
optimization groups. Its optional Rust benchmarks remain explicitly disabled;
the patch only changes benchmark selection, not runtime assertions. The bounded
harness does not independently establish general SHA-256 or CPI conformance,
sBPF v3 behavior, compiler correctness, or binary refinement. Those remain queued.
