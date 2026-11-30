# Lean SVM Check execution report

Upstream: `29a39bbc88291bf2954b85514329bfade264b77f`

| Run | Fixtures | Passed | Failed |
| --- | ---: | ---: | ---: |
| baseline | 771 | 573 | 198 |
| fixed | 771 | 771 | 0 |

Baseline counterexample reproduced: True.

The ceiling helper is tracked as a separate compilation probe; see each run's summary and log.
Proof dependency inventories include additional axioms where present. They are not silently approved.
These are bounded execution comparisons, not universal compiler or binary correctness proofs.
Full inputs, outcomes, build logs, proof inventories, and hashes are in the adjacent files.
