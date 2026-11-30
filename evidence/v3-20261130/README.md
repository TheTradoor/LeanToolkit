# sBPF v3 and upgrade evaluation, 30 November 2026

Runtime source: `40553d3dbc9526912ee42362327c62faf67ad859`.
Upstream: `0b534f9df7dbb53c39579a1c89f827b26ae20e42`.

`evaluation.json` records the complete successful local evaluation: 1,225
positive cases and ten upstream runtime groups. All listed deliberate failure
controls were detected. `legacy-regression.json` preserves the separate v0
reproduction: 198 expected baseline failures and 771 corrected passes.

The full 432-file archive is
`../../packages/Lean_SVM_Check_v3_Evidence_2026-11-30.zip`. Extract it in the
repository root, then run `sha256sum -c EVIDENCE_SHA256SUMS`. It restores the
original `evidence/v3-0b534f9-20261130-final/` and
`evidence/v3-legacy-regression-20261130/` paths. The evaluation report's nested
hashes are relative to the former directory.

Run `python3 upgrade.py verify --input
evidence/v3-0b534f9-20261130-final/upgrade/behavior-regression` to check the saved
regression bundle. `replay` executes its copied binaries in a fresh local VM.

The current third-runtime adapter remains v0-only. Two CPI privilege-fault
controls expose a native result-representation gap and remain failed conformance
comparisons. Finite cases do not establish complete token compatibility,
compiler correctness or independent developer adoption.


CI is pinned to runtime source `40553d3`: v3/upgrade run `46382553852` and
historical Conformance run `46382546780` both completed successfully. Their
machine-readable job/step records are stored here. Both complete job logs are included.
The source was merged as `1fbbf58fc766ff3ebceff40510f85f5bda8fe98d`; the merge
tree is identical to the CI-tested source tree. The follow-up checkpoint adds
evidence, packages, the website mirror and updated documentation only.

The CI run IDs and source hashes above belong to the original development
repository. They are historical provenance, not CI runs on this repository.
Run the included workflows to obtain evidence for a new source commit.
