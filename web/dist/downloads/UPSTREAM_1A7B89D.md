# Upstream validation: 1a7b89d

Validated commit: `1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08`.
The compiler is unpatched in these runs. The corrected-model mode applies only
`0001-memcmp-model.patch`; the example runner uses the explicit optional-Rust-
benchmark patch. No compiler patch is needed.

| Check | Result |
| --- | --- |
| Original model | 573/771 pass; 198 memcmp failures |
| Corrected memcmp model | 771/771 pass |
| Existing upstream examples | 8/8 pass |
| Direct upstream Counter adapter | 13/13 pass |
| Isolated wide arithmetic | 6/6 pass |
| Negative expectation control | Exactly one failure; CLI exit 1 |
| Focused scratch allocation cases | 6/6 pass |

The six arithmetic failures recorded at `5e12d4a` are resolved by this upstream
commit. `funcUsesScratchR5` detects whether operand positions need the scratch
register and reserves r5 accordingly. Unlike our historical conservative patch,
it preserves r5 for first-operand-only and unused constants in the tested cases.
The old fix is superseded and should not be submitted.

## Reproduction

```sh
python3 check.py run --mode both \
  --revision 1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08 \
  --output evidence/reproduce-upstream-fixed --upstream-examples
python3 scripts/check_upstream_fixed.py evidence/reproduce-upstream-fixed
python3 scripts/check_scratch_reservation.py --checkout .work/upstream
python3 external.py --manifest examples/upstream-counter/manifest.json \
  --revision 1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08 \
  --output evidence/reproduce-counter
python3 scripts/check_external_negative.py \
  --revision 1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08 \
  --output evidence/reproduce-negative
python3 external.py --manifest examples/wide-mul-div/manifest.json \
  --revision 1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08 \
  --output evidence/reproduce-wide
```

Use fresh output directories. Full records are in `evidence/upstream-1a7b89d`,
`evidence/external-counter-1a7b89d`, `evidence/external-negative-1a7b89d`, and
`evidence/external-wide-1a7b89d`. The current proof audit still inventories its
original selected declarations; it is not an audit of all newly added upstream
compiler theorems. Passing these finite tests does not establish whole-compiler
correctness or binary refinement. The ceiling probe is compiled, not executed.

## Next contribution and pilot status

The six-case allocator suite checks binary RHS, comparison RHS, store values,
branch RHS, first-operand-only constants, and unused constants under five live
arguments. It is a prepared test contribution, not a new compiler fix. No PR,
issue or comment has been submitted.

Repository discovery on 26 November 2026 found upstream, this toolkit, and forks;
the newly checked `keysemails/lean-svm` fork has no differences from this pinned
upstream commit. No independent application or developer pilot is established.
Independent adoption requires an actual application and developer feedback.
