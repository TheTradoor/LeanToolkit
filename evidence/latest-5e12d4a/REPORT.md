# Lean SVM Check execution report

Upstream: `5e12d4a00f62edc2f6d0b8d72b154fc786dd64b7`

| Run | Fixtures | Passed | Failed |
| --- | ---: | ---: | ---: |
| baseline | 771 | 567 | 204 |
| fixed | 771 | 765 | 6 |

Baseline counterexample reproduced: True.

The ceiling helper is tracked as a separate compilation probe; see each run's summary and log.
Proof dependency inventories include additional axioms where present. They are not silently approved.
These are bounded execution comparisons, not universal compiler or binary correctness proofs.
Full inputs, outcomes, build logs, proof inventories, and hashes are in the adjacent files.
