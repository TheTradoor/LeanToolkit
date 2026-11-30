# Follow-up: error-path compute accounting

The cross-runtime comparison records 200,000 CU in LiteSVM and 26 CU in the
independent Lean VM for both unauthorized raw-write probes. Both reject the
write and preserve the original account state. This follow-up isolates one
runtime setting; it does not change the production runner or its CI gate.

We copied the account runner into a separate diagnostic crate, added a direct
dependency on its already-locked `agave-feature-set = 3.1.3`, and compared two
configurations. Both rebuild the builtins after applying their feature set.
Only the second configuration deactivates `deplete_cu_meter_on_vm_failure`.
Signature and blockhash verification remain enabled.

| Input | LiteSVM default | LiteSVM with only CU depletion disabled | Independent Lean VM |
| --- | ---: | ---: | ---: |
| `fault/raw-read-only-write` | 200,000 | 24 | 26 |
| `fault/raw-foreign-owner-write` | 200,000 | 24 | 26 |

The diagnostic default output is byte-identical to the original reference
output. Toggling the named feature changes only `compute_units` in the observed
records. Result codes, raw errors and all account observations remain identical.
This isolates the full-budget depletion behavior for these two fixtures. The
remaining two-CU difference is not isolated by this experiment.

The pinned Agave loader consumes the remaining meter on qualifying VM failures
when this feature is enabled. It can map account-memory access violations to
`ReadonlyDataModified` or `ExternalAccountDataModified`. The independent VM
checks account rules after execution. The source and measurements are consistent
with the different failure mechanisms; do not infer universal runtime or mainnet
feature parity from two inputs.

Evidence and the standalone diagnostic crate are in
`evidence/runtime-cu-diagnostic-496af74/`. No upstream source was modified. The
diagnostic is separate from the immutable runtime evaluation ZIP.

From the repository root, replay each mode using the same program and fixtures:

```bash
cargo run --locked --release \
  --manifest-path evidence/runtime-cu-diagnostic-496af74/Cargo.toml \
  --bin cu-mode-probe -- \
  evidence/accounts-dd409de/runtime-faults/program.so \
  evidence/accounts-dd409de/runtime-faults/fixtures.jsonl default

cargo run --locked --release \
  --manifest-path evidence/runtime-cu-diagnostic-496af74/Cargo.toml \
  --bin cu-mode-probe -- \
  evidence/accounts-dd409de/runtime-faults/program.so \
  evidence/accounts-dd409de/runtime-faults/fixtures.jsonl no-deplete
```

Use the repository's pinned Rust toolchain. This is a diagnostic test environment,
not a recommendation to disable runtime behavior in a validator or production
system. It does not alter the main matrix's recorded 200,000-versus-26 result.
