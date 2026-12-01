# Independent sBPF v3 runtime comparison

The bounded account contract now supports a third execution path for sBPF v3:
the native Lean model, the identical compiled program in LiteSVM 0.18.2 / Agave
4.3.2, and the program in MidTermDev's independent Lean interpreter. This is
account-level comparison, not whole-transaction or general compiler equivalence.

The v3 compiler is pinned to aeyakovenko/lean-svm commit
`0b534f9df7dbb53c39579a1c89f827b26ae20e42`. The independent runtime is pinned to
[MidTermDev/lean-Solana-client](https://github.com/MidTermDev/lean-Solana-client/tree/4924368b6438b5adaaf023becf2858f9f83a0d2a)
at `4924368b6438b5adaaf023becf2858f9f83a0d2a`. The compiler is built from pinned
C source; no checked-in bootstrap binary is run. The small observation adapter
calls the unmodified loader and Sbpf.process, explicitly selecting interpreter
execution. All relevant C/header/Lean source files are hash-locked.

## Recorded observations, 1 December 2026 UTC

- All 41 positive account cases match the explicit expected state and program
  code in all three paths. The two VMs also report identical compute units.
- The wrong-expectation control fails in all three paths, even though those
  paths agree with each other. Agreement does not override the specification.
- Both VMs reject two unauthorized writes and restore the initial accounts.
  The native model flags its missing permission semantics. Raw VM faults
  remain unmapped failures, not successful equivalence results.
- On both raw-write controls, LiteSVM reports 26 CU and this independent
  interpreter reports 200,000 CU. Strict CU comparison correctly fails. These
  are error-path observations under the exact pinned configurations; they do
  not establish a security exploit or the root cause of the accounting gap.

These recorded matrix results freshly execute the independent interpreter against
native Lean/LiteSVM inputs and observations from the verified 30 November v3
bundle. They do not claim a fresh local reference-runtime run. The existing
1,225-case evaluation count is unchanged: these 41 cases are replays of its
account suite, not 41 additional unique cases. The new CI path below generates
fresh reference observations before running the third runtime.

## Reproduce all three observations

Use Linux x86-64, a C compiler, Lean 4.36.0, Rust 1.97.1, Python and Git.

```sh
mkdir -p .work
git clone https://github.com/MidTermDev/lean-Solana-client .work/lean-solana-client-v3
git -C .work/lean-solana-client-v3 checkout --detach 4924368b6438b5adaaf023becf2858f9f83a0d2a
python3 scripts/validate_v3.py --output evidence/fresh-v3 \
  --runtime-source .work/lean-solana-client-v3
```

The v3 GitHub workflow runs this command, including three-runtime negative
controls. To compare an already produced accounts suite:

```sh
python3 scripts/check_runtime_matrix.py \
  --accounts-suite evidence/fresh-v3/accounts \
  --runtime-source .work/lean-solana-client-v3 \
  --output evidence/matrix-v3
```

To replay one copied failure without the original account-evidence location:

```sh
python3 runtime_matrix.py \
  --accounts-evidence evidence/matrix-v3/runtime-faults/account-evidence \
  --runtime-source .work/lean-solana-client-v3 \
  --case fault/raw-read-only-write \
  --output evidence/replayed-v3-fault --require-cu-match
```

That control exits 1 because the mismatch is expected. The suite wrapper exits
0 only when positive cases pass and the negative controls fail as specified.
Exit 2 means invalid evidence, a build error or an execution error.

## Evidence and boundaries

Reports retain the compilation target, compiler and runtime revisions, reference
runtime, adapter/source/binary hashes, complete account observations, exact field
and byte differences, and compute-unit deltas. The loader validates the exact
revision/runtime/target combination and the ELF version flag. A rehashed v0/v3
label mismatch is rejected. Unknown targets and altered runtime sources are
rejected. Hashes establish content integrity, not remote attestation.

The v0 adapter and source pin remain separate. Its historical observations and
CU gap must not be relabeled as this v3 result. See [RUNTIME_MATRIX.md](RUNTIME_MATRIX.md).

Scope remains zero to three distinct supplied accounts, deterministic public
test identities, up to 64 initial data bytes per account, 136 instruction bytes,
200,000 CU, and zero Clock. The independent interpreter receives signer flags;
LiteSVM checks actual locally signed transactions. CPI, arbitrary deployed program
addresses, account aliases/resizing, historical sysvars, fee-payer equivalence,
and all-instruction compatibility are outside this matrix. No mainnet transaction
is sent. The live SPL Token probe panel is a separate operation.
