# Lean SVM Check execution report

Upstream: `1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08`

| Run | Fixtures | Passed | Failed |
| --- | ---: | ---: | ---: |
| baseline | 771 | 573 | 198 |
| fixed | 771 | 771 | 0 |

Baseline counterexample reproduced: True.

The ceiling helper is tracked as a separate compilation probe; see each run's summary and log.
Proof dependency inventories include additional axioms where present. They are not silently approved.
These are bounded execution comparisons, not universal compiler or binary correctness proofs.
Full inputs, outcomes, build logs, proof inventories, and hashes are in the adjacent files.
