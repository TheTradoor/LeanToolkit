# Lean verdict checker

The current CLI obtains per-case PASS/FAIL decisions and ordered reason codes
from a Lean 4.36.0 executable. This applies to the built-in corpus, external Lean
programs, account/CPI fixtures, the three-runtime matrix, and program upgrades.
Verification, replay, failure reduction and live token probes call these same
comparison paths. Python does not supply precomputed equality flags to Lean.

## Build and run

Install Lean 4.36.0 and a C toolchain on Linux x86-64. The checksum-pinned Lean
installation is in `.github/workflows/v3.yml`. The checker uses only Lean's
standard distribution; it has no third-party Lake packages.

```sh
python3 lean_checker.py build
python3 -m unittest discover -s tests -v
python3 scripts/recheck_lean_verdicts.py --output evidence/my-checker-review.json
```

Normal comparison commands build the checker automatically when needed. A
source/binary checksum pair prevents reuse after source changes. Missing Lean,
a failed build or proof audit, timeout, malformed response, and invalid inputs
stop the command with an operational error. There is no Python verdict fallback.
The outer CLI retains exit codes 0 (all selected cases pass), 1 (comparison
failure) and 2 (input or operational error). The internal executable returns 0
for a successfully evaluated request even when its JSON contains failed cases.

## What is checked

| Profile | Lean decision rules |
| --- | --- |
| Built-in corpus | Native and runtime results equal the independently supplied expectation; code, data, lamports and metadata flags are checked. |
| External program | The same comparison, plus the existing mapped-runtime-error policy. |
| Accounts | Complete ordered account records and code match expectations; model limitations and unexpected runtime faults fail closed. |
| Bounded CPI | Complete ordered accounts, exact runtime error, result code and return data match expectations; native model limitations fail closed. |
| Three-runtime matrix | All three states match expectations; unmapped faults and model gaps fail; CU equality is required only when requested. |
| Upgrade | Both binaries meet their respective expectations, including exact runtime errors and return data; candidate CU stays within its absolute and increase budgets. |

Account equality includes ID, address, owner, signer/writable/executable flags,
lamports and every data byte. Return data compares both program ID and bytes.
An explicit candidate expectation does not relax the baseline expectation.
An expected raw upgrade fault includes its exact error string; two null codes
alone are insufficient. In the matrix, unmapped raw faults always fail.

Compute arithmetic uses unbounded `Nat`, with bounds checked during decoding.
`candidate ≤ baseline + permittedIncrease` is proved equivalent to the signed
delta rule. A decrease cannot wrap or become a false budget violation. JSON
integers reach Lean directly from Python without a JavaScript number conversion.

## Kernel-checked properties

`checker/LeanToolkit/Core.lean` contains the executable rules and proofs. Five
theorems establish acceptance if and only if the explicit contract holds for
the single-account, account, bounded CPI, matrix and upgrade rules. Additional theorems prove
shared wrong answers are rejected, full runtime accounts match, model gaps and
unmapped matrix faults are rejected, candidate overrides preserve the baseline
check, accepted upgrades satisfy both budgets, signed-delta equivalence, and
decreasing-compute behavior.

`checker/LeanToolkit/Audit.lean` audits all 13 theorem declarations. It rejects
unfinished proofs and any axiom outside Lean's `propext`, `Quot.sound` and
`Classical.choice`. No `sorry`, custom axiom or `native_decide` is used. The build
must pass this audit before the Python bridge records a usable checker build.

The recorded migration check reevaluates 7,865 observations, preserving 874
known failures with zero verdict or reason-code differences. Identical request
groups are deduplicated; different historical versions can still contain the
same program cases. These numbers measure migration compatibility, not new
unique coverage or fresh VM execution. See
[`lean-checker-2026-12-02.json`](../evidence/lean-checker-2026-12-02.json).

## Boundaries and remaining Python

These are proofs of the typed checker rules. They do not prove correctness of
the tested programs, sBPF compiler, runtime, cryptography, JSON parser, native
code generation, operating system, or the entire toolkit. They do not establish
that observations came from an authentic execution or that supplied expectations
are correct. The protocol decoder, harness-to-checker field mapping, and native
executable remain part of the trusted execution boundary.

Python still generates fixtures and independent oracle values, validates input
and evidence contracts, builds and invokes programs, calculates diagnostic byte
paths and report totals, enforces workflow policy, captures RPC state, packages
evidence, and orchestrates reduction/live runs. Rust remains the independent
LiteSVM execution path. The browser is a JavaScript evidence viewer; it does not
execute the Lean kernel. Historical archives remain unchanged and retain their
original Python decision implementation and tool requirements.

New reports and live-run provenance include `verdict_engine` with protocol,
Lean version, checker binary hash and source hashes. This is reproducibility
metadata, not remote attestation. Old reports remain readable and are rechecked
by the current Lean engine when passed to current CLI verification commands.
