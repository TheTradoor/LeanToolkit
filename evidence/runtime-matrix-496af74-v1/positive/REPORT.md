# Runtime comparison

41/41 cases passed.

| Case | Result | CU delta: Lean VM - LiteSVM | Reasons |
| --- | --- | ---: | --- |
| one/valid-signer | pass | 0 |  |
| one/zero-amount | pass | 0 |  |
| one/max-value | pass | 0 |  |
| one/overflow | pass | 0 |  |
| one/missing-signer | pass | 0 |  |
| one/wrong-authority | pass | 0 |  |
| one/wrong-owner | pass | 0 |  |
| one/read-only | pass | 0 |  |
| one/no-accounts | pass | 0 |  |
| one/empty-data | pass | 0 |  |
| one/short-instruction | pass | 0 |  |
| one/long-instruction | pass | 0 |  |
| one/unknown-op | pass | 0 |  |
| one/empty-state | pass | 0 |  |
| one/short-state | pass | 0 |  |
| one/exact-state | pass | 0 |  |
| one/extra-read-only | pass | 0 |  |
| one/wrong-signer-account | pass | 0 |  |
| two/transfer | pass | 0 |  |
| two/zero-amount | pass | 0 |  |
| two/exact-balance | pass | 0 |  |
| two/underflow | pass | 0 |  |
| two/receiver-overflow | pass | 0 |  |
| two/insufficient-accounts | pass | 0 |  |
| two/receiver-wrong-owner | pass | 0 |  |
| two/receiver-read-only | pass | 0 |  |
| two/receiver-short-state | pass | 0 |  |
| two/rollback-both-writes | pass | 0 |  |
| two/extra-read-only-preserved | pass | 0 |  |
| two/extra-signer-preserved | pass | 0 |  |
| two/swapped-account-order | pass | 0 |  |
| two/distinct-balances-lamports | pass | 0 |  |
| two/alignment-40 | pass | 0 |  |
| two/alignment-41 | pass | 0 |  |
| two/alignment-42 | pass | 0 |  |
| two/alignment-43 | pass | 0 |  |
| two/alignment-44 | pass | 0 |  |
| two/alignment-45 | pass | 0 |  |
| two/alignment-46 | pass | 0 |  |
| two/alignment-47 | pass | 0 |  |
| two/alignment-48 | pass | 0 |  |

A passing row matches explicit expectations in all three observations.
Raw runtime faults remain failures even when account rollback agrees.
Existing native/LiteSVM evidence is reused; only Lean VM execution is fresh.
Hashes provide integrity, not execution authentication. See docs/RUNTIME_MATRIX.md.
