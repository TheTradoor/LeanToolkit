# Runtime comparison

0/2 cases passed.

| Case | Result | CU delta: Lean VM - LiteSVM | Reasons |
| --- | --- | ---: | --- |
| fault/raw-read-only-write | FAIL | -199974 | litesvm_vs_expected, leansol_vs_expected, native_model_contract_violation, unmapped_runtime_fault, compute_units_differ |
| fault/raw-foreign-owner-write | FAIL | -199974 | litesvm_vs_expected, leansol_vs_expected, native_model_contract_violation, unmapped_runtime_fault, compute_units_differ |

A passing row matches explicit expectations in all three observations.
Raw runtime faults remain failures even when account rollback agrees.
Existing native/LiteSVM evidence is reused; only Lean VM execution is fresh.
Hashes provide integrity, not execution authentication. See docs/RUNTIME_MATRIX.md.
