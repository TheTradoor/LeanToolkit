# LeanToolkit

We are building an independently implemented execution system in Lean. The first
runnable component is [`engine/`](engine/README.md): an original bytecode decoder,
assembler and interpreter with bounded memory, execution traces and atomic
sandbox results. Counter, value-transfer and a three-function nested counter run
through this core. It supports 58 sBPF v3 opcodes with bounded ELF loading, a fixed stack and internal
function calls. This remains a bounded execution profile, not the full Solana VM
or a compiler for arbitrary Lean programs.

```sh
cd engine
lake build
.lake/build/bin/lean-engine example nested-counter nested-counter.bin
.lake/build/bin/lean-engine pack-elf nested-counter.bin 0 nested-counter.elf
.lake/build/bin/lean-engine run-elf nested-counter.elf examples/counter-input.json
```

The core has no third-party Lake packages or external VM execution path. Builds
use official Lean 4.36.0 and its C backend. Python and Rust remain in the supporting
test toolkit, including a pinned external interpreter used only for comparison.
See [system architecture and implementation stages](docs/INDEPENDENT_SYSTEM.md).

## Compile a program in Lean

[`compiler/`](compiler/README.md) implements our own typed bounded source language,
stack allocation and sBPF code generation. A separate
[`weighted-records`](apps/weighted-records/README.md) package uses that public library
to compile and run checked batch calculations, with atomic rollback on failure.

```sh
cd apps/weighted-records
lake build
.lake/build/bin/weighted-records compile records.elf
.lake/build/bin/weighted-records run ../../web/dist/downloads/compiled-records-success-input.json
```

This compiles an explicit embedded language constructed in Lean, not arbitrary
Lean functions. Source, compiler and engine are owned Lean implementations; the
supporting conformance toolkit remains separate.

## Supporting conformance toolkit

LeanToolkit compares Lean models with compiled sBPF execution and checks supplied
Solana program binaries before an upgrade. Run the same signed local
transactions against a baseline and candidate, inspect account-byte and error
changes, enforce compute budgets, and replay a failing case from saved evidence.

Per-case verdicts now come from a [Lean 4 checker](docs/LEAN_CHECKER.md) with
13 kernel-checked properties. Python orchestrates execution, prepares independent
expectations and renders reports; Rust runs the reference VM. Install Lean 4.36.0
even when comparing supplied binaries. This does not formally verify the tested
programs or the entire toolkit.

```sh
python3 lean_checker.py build
python3 upgrade.py run --manifest path/to/manifest.json \
  --baseline before.so --candidate after.so --output evidence/upgrade
python3 upgrade.py replay --input evidence/upgrade \
  --case CASE_ID --output evidence/replay
python3 upgrade.py minimize --input evidence/upgrade \
  --case CASE_ID --output evidence/reduced
```

See [program upgrade inputs and limits](docs/PROGRAM_UPGRADES.md). The integration
uses real SPL Token and Pinocchio artifacts with explicit expectations. An
independent developer pilot remains pending.

[Failure reduction](docs/FAILURE_REDUCTION.md) removes unnecessary fixture
accounts, state suffixes and instruction bytes while retaining the exact failure
signature. Each proposal executes both binaries; the final result is replayed
independently. Reduction can finish with no size change and does not claim a
globally minimal case.

[State capture](docs/STATE_CAPTURE.md) prepares upgrade inputs from declared RPC
accounts and deployed programs. It retrieves all replay state and program bytes
in one final account batch, records slot/cluster provenance, and keeps explicit
developer expectations. Saved bundles support comparison, reduction and offline
replay. A read-only mainnet example and controlled real-program/CPI tests are
included; this is current-state testing in a local VM, not historical replay.

```sh
# Set LEANTOOLKIT_RPC_URL in your environment first.
python3 upgrade.py capture --request examples/state-capture/request.json \
  --candidate path/to/candidate.so --output evidence/captured
python3 upgrade.py verify-capture --input evidence/captured
```

The [current sBPF v3 profile](docs/SBPF_V3.md) pins upstream `0b534f9`, Lean 4.36.0,
Rust 1.97.1, LiteSVM 0.18.2, and Agave 4.3.2. It adds bounded caller/callee CPI,
rollback and privilege controls, and keeps the historical v0 runner available.

```sh
python3 scripts/validate_v3.py --output evidence/current-evaluation
```

The [bounded three-runtime v3 comparison](docs/RUNTIME_MATRIX_V3.md) checks 41
account cases in the native Lean model, LiteSVM and a separately pinned Lean
interpreter. All positive state/result/CU observations match; deliberately wrong
expectations and raw permission faults remain failing controls. This is a replay
of the account suite, not additional unique coverage. The [historical v0 comparison](docs/RUNTIME_MATRIX.md)
keeps its original runtime pin and evidence.

See [recorded execution evidence](evidence/v3-20261130/README.md) and
[reproduction instructions](REPRODUCE.md). The current source distribution
includes both the v3 profile and historical v0 tools.

## Project name and compatibility

LeanToolkit was previously named Lean SVM Check. Earlier release archives,
checksums, report-format identifiers and extraction directories retain their
original names so existing reports and reproduction commands remain compatible.

Repository: [TheTradoor/LeanToolkit](https://github.com/TheTradoor/LeanToolkit).
The complete viewer runs locally from `web/dist`; no hosted account is required.
See the commands below. This repository starts from a curated source snapshot;
historical result files identify their original execution sources.

## Verified revisions

| Upstream revision | Upstream model | Patched memcmp model | Ceiling probe |
| --- | --- | --- | --- |
| `29a39bbc88291bf2954b85514329bfade264b77f` | 573 passed, 198 failed | 771 passed, 0 failed | Compilation fails |
| `3362ad7e9ee77a16002aa3b4e32886e3081de2e4` | 567 passed, 204 failed | 765 passed, 6 failed | Compiles; not executed |
| `5e12d4a00f62edc2f6d0b8d72b154fc786dd64b7` | 567 passed, 204 failed | 765 passed, 6 failed | Compiles; not executed |
| `1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08` | 573 passed, 198 failed | 771 passed, 0 failed | Compiles; not executed |
| `3b8be71ca38256d53f7887c7329eec2fb3b0a83c` | 573 passed, 198 failed | 771 passed, 0 failed | Compiles; not executed |
| `dd409de0246dbf6ca132a1c615575f659d00e64c` | 771 passed, 0 failed | Not needed; upstream native model | 155 separate execution cases pass |
| `0b534f9df7dbb53c39579a1c89f827b26ae20e42` (sBPF v3) | 771 passed, 0 failed | Not needed; upstream native model | 155 separate execution cases pass |

At `dd409de`, use `--mode baseline` to test the upstream model without a memcmp
patch. The historical `fixed` and `both` modes are rejected for this revision.
Its upstream runner passes ten runtime groups (eight examples, security, and
compiler optimization checks). The current Counter requires exactly eight state
bytes and uses the separate `examples/upstream-counter-exact` manifest.

The default remains the historical reference revision, `29a39bb`. Revisions
`3362ad7` and `5e12d4a` remain diagnostic targets with six arithmetic failures.
Upstream `1a7b89d` resolves those six cases without our compiler patch; the
separate memcmp model correction is still required. All five revisions pass
the eight upstream examples. A failed run exits with `1`; exporting or viewing
its report does not change its verdict.

The new helper-error fixtures expose ten false-success results at `1a7b89d`;
all 21 helper cases pass at `3b8be71`. Seventeen recursive-loop controls pass
at both commits. The existing 771-case corpus did not detect the helper defect.

The website's **Compare arithmetic fix** control loads `5e12d4a` and `1a7b89d`
with identical fixtures. **Compare memcmp fix** pairs a fresh historical native-model
run with `dd409de`, resolving all 198 memcmp mismatches. The external viewer accepts a report and its exact
manifest. Both viewers validate locally without uploading report contents.

See [the upstream validation note](docs/UPSTREAM_1A7B89D.md) for results,
reproduction commands, and contribution status.

The original memory-comparison witness compares `[7, 1]` and `[7, 2]` over
two bytes: the original Lean model returns `0`, while the compiled program and
reference return `-1`. All 198 baseline memcmp failures expose this model defect.

See [the reference execution report](evidence/v021-release-reference/REPORT.md),
[the candidate report](evidence/v021-release-candidate/REPORT.md), and
[the arithmetic regression note](docs/UPSTREAM_REGRESSION.md).

## Portable reports and local comparison

Every completed run writes `portable-report.json`, including failed runs.
The file contains exact fixture bytes, model and runtime outputs, reference
results, source and artifact hashes, proof dependency inventories, and binary
sizes. It can be imported into either slot of the website. Import validation
runs in a browser worker; no report file is uploaded to a server.

To package an existing evidence directory or validate an exported report:

```bash
python3 check.py export --input evidence/local --output my-report.json
python3 check.py validate --input my-report.json
```

`validate` checks format, checksums, identities, independently calculated
reference values, verdicts, and summary consistency. It does not authenticate
the report's origin or prove that the claimed executions occurred. Self-reported
metadata can be forged together with matching checksums.

The comparison view pairs identical fixtures by ID. Different input bytes are
excluded and counted separately. Different fixture contracts, runtime settings,
Lean versions, oracle code, fixture entrypoints, or runtime-runner sources block
comparison. CU deltas are additionally withheld if runtime executable hashes or
Rust toolchains differ. Compiler revisions and model versions may differ;
those differences are the intended subject of comparison.

The portable contract supports one or both execution modes, up to 25,000 cases
and a 64 MiB file. Reports from the initial release can be exported without
rerunning; absent binary-size metadata is displayed as unavailable. The byte
arrays preserve 64-bit values without passing them through JavaScript floating
point arithmetic. Opcode 3 remains reserved in the arithmetic entrypoint and
is rejected by the reference.

## Historical v0 reproduction

Tested on Linux x86-64 with Python 3.12, Lean 4.36.0, Rust 1.95.0, and a C build
toolchain. `git`, `lake`, `cargo`, and `rustc` must be on `PATH`. The first run
requires network access to GitHub and the Rust package registry.

The project pins Rust in `rust-toolchain.toml`. Install Lean 4.36.0 with your
normal Lean toolchain manager, or use the checksum-pinned installation in
[the CI workflow](.github/workflows/conformance.yml).

From this directory:

```bash
python3 -m unittest discover -s tests -v
cargo fmt --manifest-path runner/Cargo.toml --check
cargo clippy --locked --release --manifest-path runner/Cargo.toml --all-targets -- -D warnings
python3 check.py run --mode both --output evidence/local --upstream-examples
```

Use a new or empty output directory for each run. Existing evidence is never
overwritten. The tool creates and manages `.work/upstream`, fetches the selected pinned
upstream revision, installs its small test overlay, and applies the included
patches there. A workspace lock prevents overlapping runs from modifying that
checkout. The original upstream repository remains separate.

The default corpus is deterministic. Change its random sample without changing
the boundary fixtures:

```bash
python3 check.py run --mode fixed --seed 42 --random-cases 256 --output evidence/seed-42
```

For a failing baseline suitable for testing a CI gate:

```bash
python3 check.py run --mode baseline --output evidence/original
```

That command exits with `1` when the original mismatch is reproduced. `both`
exits successfully only when the original equal-prefix mismatch is reproduced
and the corrected execution corpus passes. Operational errors exit with `2`.

## Supported comparisons

| Surface | Cases |
| --- | --- |
| `sysMemcmp` | Lengths 0 through 64, equal buffers, late differences, signed ordering, ignored suffixes |
| Checked addition/subtraction | Representable results, overflow and underflow |
| `mulDiv64` | Small and wide intermediates, exact/inexact results, zero denominator, quotient overflow |
| `isqrt64` | Perfect squares, adjacent values, and 64-bit boundaries |
| Fixture entrypoints | Read-only state, insufficient state data, malformed instruction data, invalid operation |

All inputs arrive through instruction bytes. The native evaluator executes the
same Lean entrypoint against a constructed aligned Solana input buffer. The
runtime runner uses one independent LiteSVM instance per fixture with normal
transaction checks enabled.

The comparison observes exit/error codes, all bytes of the single state account,
and its lamports. The runtime also checks that its owner and executable flag
remain unchanged. Canary bytes surround the output. On an instruction error,
the model adapter compares the rolled-back program state; transaction fees and
the fee payer are outside this projection.

The built-in corpus has a fixed fixture contract. The separate external adapter
accepts one Lean source module and up to 256 explicit fixtures within the same
one-account bounds. It does not infer application specifications, handle arbitrary
account layouts, or verify whole Solana programs. Duplicate accounts and general
runtime access-fault modeling remain outside coverage.

## External programs

```bash
python3 external.py --manifest examples/capped-counter/manifest.json \
  --output evidence/my-counter
```

The capped-counter example passes twelve cases. The source, manifest, generated
native adapter, binary, and execution records are retained beside `report.json`.
Expectations are supplied by the fixture author, not the built-in integer oracle.
External reports use the separate External reports viewer, which accepts their
exact report and manifest pair.
See [the external fixture contract](docs/EXTERNAL_FIXTURES.md) and
[the token transfer guide](docs/TOKEN_TRANSFER_GUIDE.md).

## Proof evidence

The tool inventories seven selected upstream theorem declarations, plus the two
new `sysMemcmp` theorems in corrected mode. It obtains transitive axiom
dependencies from Lean's environment. Missing declarations and `sorryAx` fail
the audit; the new theorems may use only the listed core logical axioms.

In the tested toolchain, three selected upstream declarations include additional
native `bv_decide` axiom dependencies. Their complete names appear in
`proofs.json`. The tool reports these dependencies without adding them to its
core-axiom policy. The two new memory-comparison theorems use only core axioms.
They cover zero-length comparison and comparison of a range with itself.

To make additional dependencies fail the overall check:

```bash
python3 check.py run --mode fixed --strict-proof-dependencies --output evidence/strict
```

With the reviewed upstream revision, this stricter policy is expected to fail
even if every execution fixture passes. A source proof, a finite execution test,
and a binary refinement proof remain separate claims. No compiler correctness
or binary refinement proof is supplied by this tool.

## Known compiler boundary

`Conformance.ceilingProbe` isolates a call to `mulDiv64Ceil`. At revision
`29a39bb`, compilation fails with an `expected scalar value for register` error
involving an unboxed constructor value. The exact output is retained in
`ceiling-compile-probe.log` for each run.

Ceiling division is not counted in the built-in 771-case corpus. A separate
155-case external suite now executes it at `dd409de`; see the validation note.
In the historical reports, At revision `3362ad7`, the probe reports
`compiled_not_executed`. Successful compilation has not been promoted to
execution coverage. The current profile adds bounded SHA-256 and CPI suites separately; complete
Clock semantics and general CPI models remain outside coverage.

## Evidence format

Each run records:

- The fixed upstream revision, tool versions, source hashes, fixture hash, and artifact hashes.
- All fixture inputs, native model outputs, and LiteSVM outputs.
- Each disagreement against the independent reference and between the two executions.
- Selected theorem statements' scope labels and actual axiom inventories.
- Build logs, compilation probes, and optional upstream example results.
- Failing fixtures and a reduced equal-prefix counterexample with replayed outcomes.

The reducer greedily shortens the comparison and reduces byte values while
preserving that specific failure class. It does not claim global minimality.
Source changes during a run invalidate the final report. The output hash
identifies the examined bytes; it is not a proof about those bytes.

## Included upstream changes

`patches/0001-memcmp-model.patch` corrects the source model and adds two small
theorems. `patches/0002-optional-rust-benchmarks.patch` separates explicitly
disabled Rust comparisons from the mandatory example tests, so a clean setup
without Solana platform tools can finish its functional test run.

Both are applied to the managed checkout. Keep them separate when proposing
upstream changes. The conformance corpus and before/after evidence supply the
reproducer and regression validation for the first patch.

An additional, opt-in compiler proposal reserves `r5` when constants are
rematerialized. It prevents a live multiply intermediate from being overwritten
by a scratch constant. It is not automatically applied by the main CLI.

```bash
python3 scripts/check_compiler_patch.py --output evidence/compiler-check
```

This command requires the six known failures before the patch, no failures
afterward, and all eight upstream examples to pass with the patch. See
[the root-cause analysis](docs/UPSTREAM_REGRESSION.md). The proposal has not been
submitted or accepted upstream.

The workflow has separate checks for the passing reference and the six known
candidate regressions. The latter verifies reproduction of a failure, not
compiler correctness. See `RELEASE_NOTES.md` for the actual CI publication status.

## Website source

The `web/` directory contains the static viewer and its JavaScript tests:

```bash
node --test web/tests/*.test.mjs
python3 -m http.server 8080 --directory web/dist
```

Open `http://localhost:8080`. Localhost provides the secure context required by
Web Crypto and module workers. Source ZIP links point to GitHub; recorded report
files are included locally. To build a deterministic evaluation ZIP, run
`python3 scripts/package_repro.py --output /tmp/LeanToolkit-source.zip`.

Verify the extracted release bytes with `sha256sum --check SHA256SUMS`.

## Account metadata and authorization

The separate account adapter passes 41 bounded cases at `dd409de`, including
owner/signer checks, one/two-account writes, rollback, and preserved extra accounts.
One wrong expectation and two raw runtime faults are detected by explicit controls.
Run `python3 scripts/check_accounts.py --output evidence/account-check`.
See [the contract and limits](docs/ACCOUNT_FIXTURES.md).


## Live validation

The website can show actual token-transfer probe execution, distinct inputs, unexpected mismatches and per-case evidence. This bounded live probe set is separate from the recorded Lean/sBPF v3 evaluation. See [Live validation](docs/LIVE_VALIDATION.md) for counter definitions, reproduction, scheduling, retention and publisher setup.

### Fault accounting and Lean transfer contracts

Run `python3 scripts/reproduce_contracts.py --output evidence/contracts-first-run`
to isolate the pinned account-fault compute discrepancy and test fresh VM execution
against a separately proved Lean transfer model. See [the reproduction guide](docs/FAULT_CU_AND_TRANSFER.md)
for prerequisites, six additional model properties and exact proof boundaries.

### Bounded CPI contracts in Lean

Run `python3 scripts/check_cpi_spec.py --output evidence/cpi-spec-first-run`
to compile and execute the caller/callee pair against a separate Lean transaction
specification. Twelve audited properties, 70 fresh comparisons and fourteen
rejected corruptions cover authorization, u64 boundaries, full account state and
rollback. See [the CPI specification guide](docs/CPI_SPECIFICATION.md) for the
reproduction command and proof boundary. The typed native caller now passes the same
70-case contract, including exact privilege faults and rollback.

The [ELF loading guide](docs/ELF_LOADER.md) documents the exact accepted V3
profile, library interface, nonzero entrypoints and unsupported-feature rejection.
