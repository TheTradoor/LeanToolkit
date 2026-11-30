# Upstream validation: 3b8be71

Validated commit: `3b8be71ca38256d53f7887c7329eec2fb3b0a83c`, compared with
`1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08`. The compiler is unpatched in these
runs. The corrected-model mode and external adapter apply the existing memcmp
model correction; the example runner explicitly skips Rust comparison benchmarks.

| Check at 3b8be71 | Result |
| --- | --- |
| Original model | 573/771 pass; 198 known memcmp failures |
| Corrected memcmp model | 771/771 pass |
| Existing upstream runtime examples | 8/8 pass |
| Direct upstream Counter adapter | 13/13 pass |
| Isolated wide arithmetic | 6/6 pass |
| Scratch allocation cases | 6/6 pass |
| Incorrect fixture expectation | Exactly one failure; CLI exit 1 |

## New execution coverage

| Suite | 1a7b89d | 3b8be71 | Interpretation |
| --- | --- | --- | --- |
| Nested Unit and scalar helpers | 11/21 pass; 10 fail | 21/21 pass | Ten dropped errors reproduced and resolved |
| Bounded recursive helper | 17/17 pass | 17/17 pass | Controls pass; no old-version loop failure is reproduced |

The ten failing helper cases return `0` from the compiled program even though
the Lean model and author-supplied expectations require `InvalidArgument` or
`InvalidAccountData`. They also commit the pre-call and continuation state writes.
At `3b8be71`, the proper error reaches the entrypoint and the transaction's
committed account data remains unchanged. Success, error precedence, malformed
input, read-only state, maximum UInt64, and trailing-byte preservation are checked.

The old generated assembly calls the wrappers without checking the returned
error. The new assembly checks the return code before loading a scalar value or
executing the continuation. This matches the upstream change from direct error
inspection to transitive `codeMayFail` classification. The 771-case built-in
corpus passes at both commits and does not detect this helper defect.

The loop fixture covers a consumed recursive result, failures at multiple
iterations, a pre-call write, and a post-call marker. It does not isolate the
specific different-result return continuation removed from `Lower.lean` by this
commit. Passing its 17 cases does not establish complete loop-join coverage.

## Reproduction

```sh
python3 check.py run --mode both \
  --revision 3b8be71ca38256d53f7887c7329eec2fb3b0a83c \
  --output evidence/my-error-update --upstream-examples
python3 scripts/check_upstream_fixed.py evidence/my-error-update \
  --revision 3b8be71ca38256d53f7887c7329eec2fb3b0a83c
python3 scripts/check_scratch_reservation.py --checkout .work/upstream
python3 scripts/check_error_propagation.py \
  --output evidence/my-error-comparison --source .work/upstream
```

Use fresh output directories. The paired script expects the old helper run to
exit 1, and the other three runs to exit 0. It checks exact failure IDs, source
and fixture equality, tool configuration, file hashes, execution records, and
committed state. It writes `error-propagation-comparison.json` only after all
expectations hold. To verify the bundled executions without rebuilding:

```sh
python3 scripts/check_error_propagation.py --output evidence --verify-existing
```

Records are in `evidence/upstream-3b8be71`, the three
`evidence/external-*-3b8be71` directories, `evidence/error-helpers-1a7b89d`,
`evidence/error-helpers-3b8be71`, `evidence/error-loop-1a7b89d`, and
`evidence/error-loop-3b8be71`. The aggregate result is
`evidence/error-propagation-comparison.json`.

The ceiling probe remains compile-only. The selected proof inventory is not an
audit of all 56 upstream compiler theorems. This finite execution evidence is not
a compiler correctness proof, security audit, or independent developer pilot.
The original six allocator contribution cases remain relevant and pass on this
commit; no upstream submission has been made as part of this validation.
