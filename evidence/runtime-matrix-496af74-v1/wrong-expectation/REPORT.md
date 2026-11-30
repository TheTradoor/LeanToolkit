# Runtime comparison

0/1 cases passed.

| Case | Result | CU delta: Lean VM - LiteSVM | Reasons |
| --- | --- | ---: | --- |
| one/valid-signer | FAIL | 0 | native_model_vs_expected, litesvm_vs_expected, leansol_vs_expected |

A passing row matches explicit expectations in all three observations.
Raw runtime faults remain failures even when account rollback agrees.
Existing native/LiteSVM evidence is reused; only Lean VM execution is fresh.
Hashes provide integrity, not execution authentication. See docs/RUNTIME_MATRIX.md.
