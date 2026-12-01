# sBPF v3 execution

The current execution pin is `0b534f9df7dbb53c39579a1c89f827b26ae20e42` in
`aeyakovenko/lean-svm`. This compiler emits sBPF v3 only. Its CLI no longer accepts
`--sbpf v0`. The harness selects the CLI and runtime from the revision and checks
the produced ELF's class, byte order, and version flag before executing it.

| Component | Current profile | Historical profile |
| --- | --- | --- |
| Lean | 4.36.0 | 4.36.0 |
| Rust | 1.97.1 | 1.95.0 |
| LiteSVM | 0.18.2 | 0.11.0 |
| Agave runtime crates | 4.3.2 | 3.1.3 |
| Runner manifest | `runner-v3/Cargo.toml` | `runner/Cargo.toml` |
| Compilation target | sBPF v3 | sBPF v0 |

Both dependency graphs are locked. Rust 1.95.0 cannot build the current Agave
crates; the harness invokes `cargo +1.97.1` explicitly for v3. Historical command
defaults and archived evidence remain available.

## Reproduce

Install Lean 4.36.0, Rust 1.97.1, Python 3.12+, Git, and a C build toolchain on
Linux x86-64. The first build fetches public upstream sources and Cargo packages.

```sh
elan toolchain install leanprover/lean4:v4.36.0
rustup toolchain install 1.97.1 --profile minimal --component rustfmt,clippy
python3 scripts/validate_v3.py --output evidence/my-v3-run
```

`--source /path/to/lean-svm` reuses a Git clone containing the pinned commit.
Use a new output directory for each run. The command executes:

| Suite | Positive cases |
| --- | ---: |
| Arithmetic and memcmp corpus | 771 |
| Six external Lean suites | 230 |
| SHA-256 expectations | 154 |
| Account authorization and rollback | 41 |
| Caller/callee CPI | 23 |
| SPL Token to Pinocchio comparison | 6 |

It also executes ten upstream runtime groups and explicit negative controls:
wrong digest, wrong account/CPI expectations, raw account faults, CPI privilege
escalation, a compiled behavior regression, and a compute-budget violation.
Successful and failed upgrade cases are replayed independently.

The top-level `report.json` records counts and hashes of the individual reports.
A successful control means the deliberate failure was detected. It does not turn
a failed comparison into a successful one.

For a single existing Lean account manifest:

```sh
python3 accounts.py --manifest examples/accounts/manifest.json \
  --revision 0b534f9df7dbb53c39579a1c89f827b26ae20e42 \
  --output evidence/my-v3-accounts
```

## Limits

The [independent v3 matrix](RUNTIME_MATRIX_V3.md) supports the bounded 41-case
account contract and its three controls. Pass `--runtime-source` with the pinned
independent checkout to run all three paths; the v3 CI workflow does this.
The historical v0 source pin and evidence remain separate. General three-runtime
compatibility, CPI in the matrix, and all-instruction equivalence are not established.

The current bounded native CPI adapter propagates privilege faults through a
separate typed channel. Both escalation probes require exact raw-fault and
rollback agreement. Historical reports retain the earlier model gaps.
General CPI, signer seeds, nested calls, account aliases, resizing, historical
mainnet replay, and an independent developer pilot remain outside these results.
