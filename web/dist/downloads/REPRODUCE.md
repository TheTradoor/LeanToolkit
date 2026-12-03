# Reproduce LeanToolkit

## Independent Lean engine

Install Lean 4.36.0 and a C toolchain on Linux x86-64. The standalone package
requires no Python, Rust, LeanClient, upstream lean-svm or third-party Lake package:

```sh
cd engine
lake build
.lake/build/bin/engine-tests
.lake/build/bin/lean-engine example nested-counter nested-counter.bin
.lake/build/bin/lean-engine pack-elf nested-counter.bin 0 nested-counter.elf
.lake/build/bin/lean-engine inspect-elf nested-counter.elf
.lake/build/bin/lean-engine run-elf nested-counter.elf examples/counter-input.json
```

Use a new output filename. See [the engine guide](engine/README.md) for the exact
instruction profile and input/output contract. From the repository root, the
optional reference qualification requires Python 3 and Rust 1.97.1:

```sh
python3 scripts/check_engine.py --output evidence/engine-first-run
```

That command also rebuilds an isolated copy of the engine package and runs it
without language tools on PATH. Its reference runner is test-only.

## Supporting toolkit

For the current sBPF v3, CPI, and upgrade evaluation, install Lean 4.36.0 and
Rust 1.97.1, then run:

```sh
python3 lean_checker.py build
python3 scripts/validate_v3.py --output evidence/current-run
```

See [the v3 profile](docs/SBPF_V3.md) for exact requirements and
[the upgrade guide](docs/PROGRAM_UPGRADES.md) to compare your own binaries.
The historical reproduction below remains available with Rust 1.95.0.

The current CLI uses the [Lean verdict checker](docs/LEAN_CHECKER.md), including
supplied-binary comparisons, verification and live probes. A failed checker build
or proof audit stops evaluation. Historical downloadable archives retain their
original implementation; use current source to reproduce the Lean migration.

## Historical v0 reproduction

This historical evaluation runs pinned upstream `dd409de0246dbf6ca132a1c615575f659d00e64c`.
It contains source and explicit expectations. It fetches the upstream source and
builds the native evaluator and sBPF programs on your machine. It is not a
prebuilt binary distribution or an independent developer testimonial.

## Prerequisites

Validated platform: Linux x86-64, Python 3.12, Lean 4.36.0, Rust 1.95.0,
Git, and a C build toolchain. GitHub and the Cargo registry must be reachable
on the first build. This workflow does not require a wallet, RPC endpoint,
GitHub login once the source is downloaded. The upstream dependency is public.

With Lean's toolchain manager and Rust's toolchain manager already installed:

```bash
elan toolchain install leanprover/lean4:v4.36.0
rustup toolchain install 1.95.0 --profile minimal --component rustfmt,clippy
```

The `lean-toolchain` and `rust-toolchain.toml` files select those versions.
If you install Lean directly, use the exact URL and SHA-256 verification in
`.github/workflows/conformance.yml`. Put its `bin` directory on `PATH`.

## Run from an extracted ZIP

Enter the extracted `lean-svm-check` directory, then:

```bash
sha256sum --check SHA256SUMS
python3 scripts/reproduce.py --preflight-only
python3 scripts/reproduce.py --output evidence/first-run
```

The first command applies to generated packages; a working source checkout can
have deliberate changes relative to its older release checksum inventory.
The preflight checks installed tools and versions. It does not install software
or test network access. Build logs retain any later fetch or compilation failure.

The single reproduction command runs:

| Stage | Required outcome |
| --- | --- |
| Native model and compiled sBPF corpus | 771 cases pass |
| Portable report validation | Recorded values and checksums are internally consistent |
| Original upstream Counter entrypoint | 19 cases pass |
| Independent SHA-256 expectations | 154 cases pass |
| Deliberately incorrect digest | Exactly one comparison fails; the control accepts that rejection |

An overall successful run exits `0` and writes `evidence/first-run/reproduction.json`.
The negative-control sub-run intentionally exits `1`; its enclosing check requires
that failure and the exact differing case. Missing tools or failed stages make
the reproduction command exit `2`. Existing output directories are refused.
Choose `evidence/second-run` for a later run.

Add `--upstream-examples` to also execute the ten upstream runtime groups.
Use `--source /path/to/lean-svm` to reuse an upstream Git clone containing the
pinned commit. That optimization does not make the first Cargo build offline.

## Inspect the result

`reproduction.json` links the three report hashes. Each execution directory
retains fixture inputs, source snapshots, model/runtime observations, compilation
logs, and compiled programs. `sha256/negative/report.json` must contain exactly
one failure: `sha256/known-0`, with `model_vs_expected` and `runtime_vs_expected`.

To view reports locally:

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory web/dist
```

Open `http://127.0.0.1:8000/` for `native/portable-report.json`, or
`http://127.0.0.1:8000/external.html` for a Counter or SHA-256 `report.json` and
its matching `manifest.json`. File validation happens in the browser. The
included sample reports remain their original recorded runs.

## Try your program

Follow `docs/EXTERNAL_FIXTURES.md` and `docs/TOKEN_TRANSFER_GUIDE.md`. Run only Lean source you
trust: compiling and evaluating a supplied module executes local code. The
adapter supports one non-signer program-owned account, at most 136 instruction
bytes and 64 state bytes. Multi-account and bounded CPI execution use separate adapters; see
`docs/ACCOUNT_FIXTURES.md` and `docs/CPI_CONTRACT.md`. General CPI and raw
memory-fault equivalence remain outside the one-account adapter contract.

Matching outputs establish agreement only for the tested inputs and observations.
Checksums do not authenticate execution origin. This package does not establish
compiler correctness, cryptographic security, or full application correctness.

