# Compare program upgrades

Run a baseline and candidate `.so` against identical local transactions. The gate
checks each binary against explicit expected account state, program or runtime
errors, and return data. It also checks the candidate's compute limit and its
increase relative to the baseline. Failed cases retain exact field and byte
paths and can be replayed from the saved directory.

This command needs Python 3.12+, Lean 4.36.0, Rust 1.97.1, and a C build toolchain
on Linux x86-64. The [Lean checker](LEAN_CHECKER.md) determines each case's verdict
and reason codes, including comparisons of supplied binaries. Build it with
`python3 lean_checker.py build`, or let the first comparison build it. No wallet,
private keys, or RPC endpoint is required.

```sh
python3 upgrade.py run \
  --manifest path/to/manifest.json \
  --baseline path/to/before.so \
  --candidate path/to/after.so \
  --output evidence/my-upgrade
```

Exit codes: `0` means every expectation and budget passed; `1` means a completed
comparison found a failure; `2` means invalid inputs or an execution/build error.
Every completed comparison writes `REPORT.md`, `report.json`, raw observations,
exact binaries, fixture inputs, and hashes. A failed comparison also writes
`failures.json` containing its failing fixtures.

## Manifest

Use `examples/token-upgrade/manifest.json` as a complete example. Required root
fields are `format` (`lean-svm-check/upgrade-v1`), `program_id` (32 bytes),
`dependencies`, and `fixtures`.

A dependency has `address` (32 bytes) and `binary` (a path relative to the
manifest). The same dependency bytes are used for both executions. Executable
programs are loaded through LiteSVM, not injected as ordinary fixture accounts.

Each fixture supplies:

- `id`, instruction `data`, ordered data `accounts`, and ordered `program_accounts`.
- `expected`: the baseline's `code`, `runtime_error`, `accounts`, and `return_data`.
- Optional `candidate_expected`: a complete, explicit intended candidate outcome.
  Without it, the candidate must meet the baseline expectation.
- Optional `max_compute_increase` (default `0`) and `max_compute_units`
  (default `200000`). These budgets apply to the candidate.

An account supplies `id`, `address`, `owner`, `signer`, `writable`, `lamports`,
`executable`, and `data`. Public keys and data are byte arrays. Initial accounts
must have 1 to 18,446,744,073,709,551,615 lamports. Balances are preserved exactly;
normal local runtime and rent checks remain enabled. The runner requires accounts
to remain present after execution.
Signed positions use the three public deterministic fixture keys in `accounts.KEYS`;
there is no private-key input. Unsigned data accounts can use other addresses.

Success is `code: 0` and `runtime_error: null`. Raw runtime faults have
`code: null` and an exact nonempty error string. Two null codes do not make two
faults equal. Custom and selected builtin program errors retain their numeric
codes and raw runtime strings. Empty return data is represented as `null`.

Changing `candidate_expected` does not relax the baseline check. If both binaries
agree with each other but violate the stated expectation, the gate fails both.

## Replay and verify

To prepare these inputs from current RPC state and deployed program binaries,
see [state and dependency capture](STATE_CAPTURE.md). Expectations remain explicit.

```sh
python3 upgrade.py verify --input evidence/my-upgrade
python3 upgrade.py replay --input evidence/my-upgrade \
  --case token/transfer --output evidence/my-replay
```

Replay validates the saved hashes, fixture identity, raw observations, and verdict
before executing the saved binaries again. It does not need the original source
paths or the original candidate file. Checksums establish internal consistency;
they do not authenticate who produced an evidence directory.

## Minimize a failing case

For a large failing fixture, use `upgrade.py minimize --input evidence/my-upgrade
--case CASE_ID --output evidence/reduced`. The reducer preserves the failure
signature, rejects unrelated errors, and re-executes the final case. Its output
`replay/` is another standalone failed upgrade directory. See the
[reduction contract and exit codes](FAILURE_REDUCTION.md).

## Executed integration


The evaluation compares the published `spl_token-3.5.0.so` and
`pinocchio_token_program.so` artifacts included in LiteSVM 0.18.2. Six explicit
SPL Transfer fixtures cover a transfer, zero amount, full balance, insufficient
funds, missing signature, and mismatched mint. Artifact bytes are checked against
the downloaded crate archive and its Cargo.lock checksum and recorded in `token-binary-provenance.json`.
Source-to-binary reproducibility of those third-party artifacts is not established.

Separate controls supply an incorrect expectation, exceed a compute budget, and
compile a callee that adds one extra unit. The last control must identify
`accounts[0].data[32]` and reproduce that failure from the saved directory.

This is an actual external-program integration. An independent developer has not
yet installed the package, provided feedback, or used it a second time.

## Boundaries

Each fixture is one signed transaction in a fresh LiteSVM instance. Baseline and
candidate use the same pinned runtime, fixed dependencies, and separate fee payer.
The payer's balance is excluded. The loader accepts supported sBPF v0 and v3 ELF
artifacts; no on-chain upgrade is submitted.

The contract permits up to 32 distinct data accounts, 8 program dependencies,
1024 instruction bytes, and 4096 bytes per account. Duplicate aliases, resizing,
and executable data-account fixtures are rejected. This is not historical mainnet
replay or a guarantee about inputs outside the supplied fixtures. Logs are retained;
log equality is not an acceptance condition.
