# Historical sBPF v0 cross-runtime comparison

For the current bounded v3 adapter, see [RUNTIME_MATRIX_V3.md](RUNTIME_MATRIX_V3.md).
This document preserves the separate historical v0 source pin and observations.

The same account fixture can now be checked against explicit expectations using
three observations: the native Lean model, a compiled program in LiteSVM, and
the identical compiled program in an independent Lean sBPF interpreter.

The first adapter targets [MidTermDev/lean-Solana-client](https://github.com/MidTermDev/lean-Solana-client/tree/496af7456abcf56e7a470251a87cf042de4913b5)
at `496af7456abcf56e7a470251a87cf042de4913b5`. It calls that revision's
unmodified `Sbpf.load` and `Sbpf.process`. Our small observation adapter exports
complete supplied account state, program return codes, raw VM status and CU
usage. It does not start the gossip client or send network transactions.

## Run

Requirements: the existing developer toolchains, Linux x86-64, and a C compiler.
The independent compiler is built from its pinned C sources. Its prebuilt
bootstrap executable is not used.

```bash
git clone https://github.com/MidTermDev/lean-Solana-client .work/lean-solana-client
git -C .work/lean-solana-client checkout --detach 496af7456abcf56e7a470251a87cf042de4913b5

# Fresh native Lean and LiteSVM evidence, including negative controls.
python3 scripts/check_accounts.py --output evidence/accounts

# Replay the exact compiled artifacts and inputs in the independent VM.
python3 scripts/check_runtime_matrix.py \
  --accounts-suite evidence/accounts \
  --runtime-source .work/lean-solana-client \
  --output evidence/matrix
```

For a developer's own bounded account fixture, first use `accounts.py` as
documented in [ACCOUNT_FIXTURES.md](ACCOUNT_FIXTURES.md), then:

```bash
python3 runtime_matrix.py \
  --accounts-evidence evidence/my-accounts \
  --runtime-source .work/lean-solana-client \
  --output evidence/my-matrix \
  --require-cu-match
```

`--require-cu-match` makes any CU difference fail the gate. Without it, CU
differences are recorded but do not independently fail an otherwise matching
case. Exit codes are `0` for all selected cases passing, `1` for a completed
comparison with failures, and `2` for invalid inputs or an execution/build error.
The suite wrapper expects its negative controls to fail and exits successfully
only when the expected failure classes are observed.

Each output contains a Markdown summary, JSON observations, exact field/byte
differences, copied input evidence, source locks, compiler/adapter hashes and
`SHA256SUMS`. A failed case receives a separate numeric-named JSON file. Replay
one case using the copied inputs, even after the original evidence is moved:

```bash
python3 runtime_matrix.py \
  --accounts-evidence evidence/matrix/runtime-faults/account-evidence \
  --runtime-source .work/lean-solana-client \
  --case fault/raw-read-only-write \
  --output evidence/replayed-read-only \
  --require-cu-match
```

This replays one existing fixture. It does not minimize a fixture or generate
new adversarial inputs.

## Recorded result, 27 November 2026

| Set | Observed result |
| --- | --- |
| 41 positive account cases | All three paths match the explicit expected state and program code. Both VMs report identical CU usage on these cases. |
| One deliberately wrong expectation | All three paths agree with each other and disagree with the expectation. The case fails. |
| Two unauthorized raw-write probes | Both VMs reject the writes and preserve the initial accounts. The native model flags its missing permission semantics. Raw runtime faults remain unmapped and fail conformance. |
| CU usage on those two raw-write probes | LiteSVM reports 200,000 CU per case; the independent VM reports 26 CU per case. Strict CU comparison fails. |

Evidence: `evidence/runtime-matrix-496af74-v1/`. The account evidence comes from
the existing pinned `dd409de` run. These local matrix runs freshly execute the
independent VM; they do not claim fresh execution of the reused native/LiteSVM
observations. A separate fresh LiteSVM replay of both raw-write probes reproduced
the recorded JSON byte for byte; see `reference-replay.json`.

The CU discrepancy is an error-path accounting difference under the tested
configurations. LiteSVM is pinned to 0.11.0 / Agave 3.1.3. Its loader contains
the `deplete_cu_meter_on_vm_failure` behavior and maps direct account-memory
access violations to permission errors. The independent VM checks the account
rule after execution and reports the executed units. This is consistent with
the measurements. A [separate controlled diagnostic](RUNTIME_CU_DIAGNOSTIC.md)
disables only CU depletion and records 24 CU in LiteSVM for both cases; all other
observations are unchanged. The remaining two-CU difference is not isolated.
No security exploit or universal compatibility failure is claimed. Both runtimes
enforce rollback on these two inputs.

## What passing means

- Complete supplied account arrays and return codes match explicit expectations.
- Native model limitations fail the gate even if another comparison matches.
- Raw VM faults cannot silently equal builtin program errors. Two null codes
  are not treated as proof of equivalent error semantics.
- Missing observations, incorrect ordering, malformed numbers, modified source
  locks and mismatched execution inputs are rejected.
- Hashes bind the copied evidence and source files; they do not authenticate
  who executed a report. A self-consistent fabricated report remains possible.

## Bounds

This adapter inherits `accounts-v1`: sBPF v0, zero to three distinct accounts,
deterministic test addresses, at most 64 initial data bytes per account and
136 instruction bytes. The program ID is the existing `[9; 32]` test address.
Each independent execution starts with a 200,000 CU budget and zero Clock.
Only programs within the existing account contract, without sysvar-dependent
behavior, are supported. Input signer flags are passed directly to the
independent interpreter; LiteSVM executes actual locally signed transactions.
These are deliberately different layers, not transaction-level equivalence.

The adapter does not cover CPI, account aliases, resizing, deployed program
addresses, fee-payer balances, arbitrary mainnet replay, all syscalls, or
compiler correctness. The underlying independent VM has broader capabilities;
this adapter does not claim to have validated them. See
[CPI_CONTRACT.md](CPI_CONTRACT.md) for the next execution milestone.
