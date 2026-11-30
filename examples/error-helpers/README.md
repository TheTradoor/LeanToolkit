# Nested helper error propagation

This fixture keeps two `@[noinline]` wrapper levels around fallible Unit and
UInt64 helpers. Input 0 returns `InvalidArgument`; input 1 returns
`InvalidAccountData`; other values succeed. Scalar success returns `value + 7`
with UInt64 wraparound. A sequential mode calls a scalar helper and then a Unit
helper, so first-error precedence and failure after a successful call are checked.

The entrypoint writes 99 before the helper call. On success it writes the result
and a continuation marker; on error the committed state must match every initial
byte. Four trailing canary bytes are preserved. Twenty-one fixtures include valid
inputs, two distinct errors, maximum UInt64, first-error precedence, read-only
state, malformed instructions, and short state.

At upstream `1a7b89d`, ten cases return success and commit state despite the Lean
model and explicit expectation returning an error. At `3b8be71`, all 21 pass.
The old assembly omits the return-code checks after the wrapper calls; the new
assembly checks the returned code and exits before the continuation on error.
No compiler patch is applied by this toolkit in either run.

Run the paired check from the repository root:

```sh
python3 scripts/check_error_propagation.py --output evidence/my-error-comparison
```

This is a synthetic compiler regression package, not an independent application
pilot or a general proof of error propagation.
