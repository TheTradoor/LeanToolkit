# Fault accounting and a Lean transfer specification

## Run from a clean checkout

Linux x86-64, Python 3, Git, a C compiler, Lean 4.36.0 and Rust 1.97.1 are
required. The pinned installation recipe is in `.github/workflows/v3.yml`.
With these tools on PATH, run:

```sh
python3 scripts/reproduce_contracts.py --output evidence/contracts-first-run
```

The command checks out the hash-locked independent runtime, builds its compiler
from C source, audits the Lean specification, executes the VMs and checks negative
controls. Existing output directories are rejected. Exit 0 means the experiment's
assertions passed; exit 2 means a build, input or assertion failure. The raw-fault
cases remain conformance failures. The command does not reinterpret them as valid
programs and does not send any on-chain transaction.

Reports, exact inputs, the recorded ELF, proof audit and disposable experimental
source are written below the output directory. Build time depends on the Cargo
cache. This workflow executes a checksum-verified recorded ELF freshly; it does
not claim to compile that ELF freshly. The regular v3 CI separately recompiles
the account example and runs the full existing corpus.

## Why the pinned fault counts differ

The original controls observed 26 CU in LiteSVM and 200,000 CU in the independent
interpreter. The reproduction reduces the input to one account with 40 data bytes
and a nine-byte instruction. It retains the compiled account example, so it is a
small input reproducer, not a claim of globally minimal bytecode.

Three fresh runs isolate the charging behavior:

- The unmodified independent interpreter reports 200,000 CU for each unauthorized
  write. Both accounts are rolled back and both error outcomes are preserved.
- Changing only the available budget to 5,000 changes each fault charge to 5,000.
- In a separate disposable source copy, removing the v0/v3 refused-access
  `units := budget` assignment produces 24 CU for each fault. All non-CU output
  remains identical to the unmodified interpreter. This is a diagnostic
  counterfactual, not a shipped patch or a generally correct accounting fix.
- An authorized write succeeds at 26 CU in the reference, unmodified interpreter,
  changed-budget interpreter and counterfactual interpreter.

The reference profile matters. LiteSVM 0.18.2's `new()` selects its compiled-in
mainnet feature list. Our feature probe records `virtual_address_space_adjustments`
false, `account_data_direct_mapping` false, and `deplete_cu_meter_on_vm_failure`
true. This is that crate's pinned configuration, not a query of current mainnet.

With those memory features disabled, Agave 4.3.2 copies account data into the
parameter buffer and checks attempted changes when deserializing it. The two
reference errors are `ReadonlyDataModified` and `ExternalAccountDataModified`.
The independent interpreter checks account write permissions during the store,
then exhausts the budget. Its v3 path uses the v0 instruction encoding, not the
v2 memory branch. The remaining 24-versus-26 difference is consistent with early
store rejection versus the completed program followed by account validation.
We do not claim that removing the budget assignment establishes runtime parity.

Source anchors at the pinned versions (crate VCS revisions recorded in their published metadata):

- [Independent runtime source](https://github.com/MidTermDev/lean-Solana-client/blob/4924368b6438b5adaaf023becf2858f9f83a0d2a/lib/Solana/Sbpf.lean): `refusal`, the
  `!v2` memory branch, and `process` rollback.
- [LiteSVM 0.18.2 source](https://github.com/LiteSVM/litesvm/blob/c848c5617d1ae4d3f832fb0ca03e30c611a7ba52/crates/litesvm/src/lib.rs): `into_basic` and `mainnet_feature_set`.
- Agave 4.3.2 [parameter deserialization](https://github.com/anza-xyz/agave/blob/a203300045b405f86c9c84308b2eae76af69ac3b/program-runtime/src/serialization.rs) and
  [VM execution/charging](https://github.com/anza-xyz/agave/blob/a203300045b405f86c9c84308b2eae76af69ac3b/program-runtime/src/vm.rs).
- Agave 4.3.2 [account permission checks](https://github.com/anza-xyz/agave/blob/a203300045b405f86c9c84308b2eae76af69ac3b/transaction-context/src/instruction_accounts.rs): `can_data_be_changed`.

No upstream source pin, runtime defaults, existing verdict rules or raw-fault
mapping is changed. The result establishes a bounded configuration/charging
explanation; it is not a security finding or a general compiler-equivalence proof.

## A separately proved transfer model

`specs/transfer/Transfer.lean` specifies two u64 balance fields stored in account
data. Preconditions are two distinct, valid-layout, writable, program-owned
accounts; signer and authority checks are modeled explicitly. This is the toolkit's
account example, not the SPL Token program and not lamport movement.

Six kernel-checked theorems establish total balance conservation, unchanged
balances on failure, missing-signature rejection, wrong-authority rejection,
exact bounded success balances, and forced rollback. `Audit.lean` rejects unfinished
proofs and axioms outside `propext`, `Quot.sound`, and `Classical.choice`.

The executable accepts exact decimal u64 inputs, rejects malformed values, and
returns a result code and both balances. The reproduction uses this Lean output
to form full-account expectations, invokes the compiled program freshly in
LiteSVM, and passes the observations to the existing Lean verdict checker.
It includes zero amounts, exact depletion, u64 boundaries, underflow, overflow,
missing signatures, wrong authority, rollback, preserved extra accounts and
alignment variants. A deliberately changed expected balance must be rejected.

The model's theorems apply to its mathematical transition. Comparing a finite
set of compiled executions to that model is a refinement test, not a universal
proof connecting the specification to compiled code. JSON/CLI decoding, field
mapping, compiler, VM and native execution remain outside these proofs.

## Recorded reproduction

The 2 December 2026 reports retain three fault/control cases and 51 transfer
comparisons, including six audited transfer properties and a rejected wrong
expectation. These are separate experiment counts, not an increase to the
existing 1,225-case coverage figure.

- [Fault CU report](../evidence/fault-cu-2026-12-02.json)
- [Transfer model report](../evidence/transfer-spec-2026-12-02.json)

The packaged source was also extracted into a clean directory and the command
completed without an existing runner target directory, Lean build directory,
or independent-runtime checkout. System toolchains and the Cargo download cache
were available. This verifies the documented handoff without claiming a fully
offline or dependency-free installation.
