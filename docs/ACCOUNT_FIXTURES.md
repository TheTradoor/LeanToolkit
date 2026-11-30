# Account metadata and authorization fixtures

The `lean-svm-check/accounts-v1` contract executes a Lean entrypoint natively and
as sBPF v0 at upstream `dd409de0246dbf6ca132a1c615575f659d00e64c`. It uses a
separate adapter and Rust executable. The existing `external-v1` contract and
its report viewer retain their one-account meaning.

```bash
python3 scripts/check_accounts.py --output evidence/account-check
```

The gate runs 41 positive comparisons, one deliberately incorrect expectation,
and two raw runtime-fault controls. A successful gate means the positive cases
match and all three controls fail for their specified reasons. It does not mean
that the raw-write programs conform to the native model.

For a supported custom entrypoint:

```bash
python3 accounts.py --manifest examples/accounts/manifest.json \
  --output evidence/my-account-run
```

Use the prerequisites in `REPRODUCE.md`. Compile only trusted Lean source: this
is a local execution harness, not a sandbox for untrusted code. Output must be a
new directory. Exit 0 means every case matches; 1 means completed comparisons
contain a mismatch; 2 means invalid input or an operational failure.

## Fixture contract

The manifest names `UserFixture.lean` and `UserFixture.entrypoint`. Its `fixtures`
array contains `id`, instruction `data`, ordered `accounts`, and `expected`.
The expected result contains a builtin program `code` and the complete ordered
account array. See the checked-in example for the precise JSON representation.

| Field | Meaning and supported bounds |
| --- | --- |
| `id` | Distinct account identifier within each fixture |
| `address` | Exact 32 bytes; one of the three test public keys in `accounts.KEYS` |
| `owner` | Exact 32-byte owning program address |
| `signer` | Whether this account signs the transaction and appears as a signer |
| `writable` | Whether the instruction may modify this account |
| `lamports` | 2,000,000 through 1,000,000,000, preserved by this contract |
| `executable` | Recorded and compared; must be false in supplied data accounts |
| `data` | Exact bytes, length 0 through 64; account size is preserved |

A fixture may supply zero through three distinct accounts. Zero and insufficient
accounts exercise parser rejection. Normal examples update one or two accounts;
a third account tests preservation of an unused account. Duplicate addresses,
duplicate IDs, malformed keys, unknown fields, boolean numeric values, and
unsupported metadata mutations are rejected before execution. Limits are 256
fixtures, 136 instruction bytes, a 512 KiB manifest, and 128 KiB of Lean source.

Test keys derive from the public, fixed Ed25519 seeds `[1; 32]`, `[2; 32]`, and
`[3; 32]`. A separate payer derives from `[240; 32]`. They are disposable local
VM identities, not funding addresses. Every fixture creates a fresh LiteSVM with
normal signature, blockhash, and transaction checks enabled. The native adapter
serializes the same account order, keys, owners, signer/writable flags, balances,
and bytes. Transaction fees affect the separate payer and are excluded from the
program-account comparison.

## Included program and independent expectations

Each state holds a 32-byte authority key, a u64 counter, and an optional suffix.
The first state must be signed by its stored authority and owned by the program.
A one-account operation adds an amount. A two-account operation subtracts from
the first counter and adds to the second. A third operation writes both counters
and then deliberately returns `InvalidArgument`. All observed program accounts
must roll back in that case, including their metadata and lamports.

Expected balances are fixture-author values specified before either execution.
Cases cover valid/missing/wrong authority, wrong signer account, wrong owner,
read-only rejection, insufficient accounts, extra accounts, arithmetic bounds,
malformed data, account ordering, and nine account-length alignment boundaries.
Every supplied account is compared, including unchanged read-only extras.

## Raw faults and model limits

A separate probe bypasses the entrypoint's owner/writable checks and attempts a
raw data write. LiteSVM rejects read-only and foreign-owner writes and restores
the original account. The current native memory model does not enforce those
VM permissions. Its attempted change is flagged as
`unmodeled_account_write_permission`; it cannot produce a passing comparison.
Runtime faults retain `code: null` and their original error text. They are never
converted to a successful program result or a fixture's expected builtin error.

The wrong-expectation control changes the expected counter from 45 to 46.
Both executions agree on 45, yet both fail against the expectation. The wrapper
checks the exact mismatch categories, rather than accepting any failing process.

The report includes source, manifest, adapter, runner, and binary hashes, the
pinned upstream revision, exact observations, and explicit scope. Reports use a
separate format and are currently inspected as JSON; the website's external-v1
importer does not support account reports.

Executable program accounts, duplicate-account aliasing, account resizing,
lamport transfers, owner changes, CPI, arbitrary syscall access faults, and sBPF
v3 remain outside this contract. Finite successful executions do not establish
compiler correctness, binary refinement, or a security audit.
