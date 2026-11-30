# Developer reproduction validation

Date: 2026-11-27 (Asia/Jakarta).
Upstream: `dd409de0246dbf6ca132a1c615575f659d00e64c`.

The developer quickstart executes the same pinned model and compiled programs
from an extracted source package. Its complete evidence is retained separately
from the v0.3.2 candidate. Source and runtime observations from earlier releases
are not rewritten.

## Observed results

| Check | Result |
| --- | --- |
| Main native-model / sBPF corpus | 771/771 pass |
| Original upstream Counter entrypoint | 19/19 pass |
| Independent SHA-256 expectations | 154/154 pass |
| Deliberately wrong expected digest | Exactly 1 failure out of 154, as required |
| Python harness and packaging tests | 54 pass |
| JavaScript viewer tests | 43 pass |
| Real SHA-256 report imports | Positive and negative reports both validate with their actual verdicts |

The positive total is 944 cases for this quickstart. The existing 230 external
fixtures include the 19 Counter cases, so do not add 19 to that older total again.
The new SHA-256 suite adds 154 distinct fixtures to the existing external coverage.

## Execution and provenance

```bash
sha256sum --check SHA256SUMS
python3 scripts/reproduce.py --output evidence/first-run
```

The package is extracted into a new directory and its internal checksums are
verified. The run starts with no `.work` directories and clones the public
upstream dependency. The environment uses already-installed Lean/Rust toolchains
and an existing Cargo dependency cache. This is a clean source/package run, not
a newly provisioned machine or an independent developer's execution.

`evidence/developer-reproduction`
retains full execution outputs and logs. SHA-256-specific evidence from the
initial isolated run is under `evidence/sha256-dd409de`.

## Scope and next steps

SHA expectations come from Python hashlib, with three fixed known-answer digests
checked first. The fixture compares all 32 output bytes and surrounding state.
See `examples/sha256/README.md` for the 0..3-descriptor / 0..129-byte bounds and
entrypoint-level rejections. Passing these cases does not establish the behavior
of invalid raw pointers or the full runtime hash syscall contract.

These are recorded maintainer executions, not independent developer results.
This historical one-account adapter does not establish general CPI or binary
refinement. Separate account and v3 adapters are documented in
`docs/ACCOUNT_FIXTURES.md` and `docs/SBPF_V3.md`. Earlier CI success applies only
to its recorded source snapshot.
