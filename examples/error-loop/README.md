# Recursive-loop error controls

The helper counts down from at most eight to zero and fails with
`InvalidArgument` when the current countdown equals the selected stop value.
The caller consumes its return value and performs a continuation write. A write
before the call must roll back on failure; successful execution writes the count
and marker, preserving trailing bytes.

Seventeen cases cover zero and maximum iteration counts, failure on the first,
middle, and final iteration, absent stop values, a rejected count above the bound,
read-only state, malformed instructions, and short state.

Both `1a7b89d` and `3b8be71` pass all 17 cases. These are bounded controls for the
inlined recursive-helper path. They do not reproduce the specific old
`return retFid` / different-result continuation branch changed by `3b8be71`.
The stronger fail-before/pass-after evidence comes from the separate helper suite.

```sh
python3 scripts/check_error_propagation.py --output evidence/my-error-comparison
```
