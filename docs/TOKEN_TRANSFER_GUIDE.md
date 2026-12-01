# Token transfer evaluation

Current-source note: the CLI now requires Lean 4.36.0 for the
[verdict checker](LEAN_CHECKER.md), including supplied-binary comparisons.
The dated ZIP below is an unchanged historical package with a Python checker;
its original prerequisites and checksum still apply to that archive only.

Compare two supplied Solana Token program binaries against explicit state, error
and compute expectations, then replay a saved failure. This guide describes a
bounded six-case evaluation; it does not establish full program compatibility.

## 1. Establish the inputs

Use Linux x86-64, Python 3.12+, Rust 1.97.1 through rustup, and a C build
toolchain. Network access is required for initial Cargo dependencies. Lean is
not required for comparing supplied `.so` files. Record OS and tool versions.

Use the evaluation package provided alongside this guide. Verify the exact file
before extracting it in a new directory:

```sh
printf '%s\n' '8a4bdd5612321c58623133c4ddbd7e329b8fb02f479be25d1ccf3dac042ce3e8  Lean_SVM_Check_v3_CPI_Upgrades_2026-11-30.zip' | sha256sum -c -
unzip Lean_SVM_Check_v3_CPI_Upgrades_2026-11-30.zip
cd lean-svm-check
sha256sum -c SHA256SUMS
python3 --version
rustup toolchain install 1.97.1 --profile minimal
rustc +1.97.1 --version
```

The ZIP contains 207 files and a historical documentation snapshot. This guide
supplements it without modifying the archive. The runtime source was tested at
toolkit commit `40553d3dbc9526912ee42362327c62faf67ad859`.

Identify two artifacts you maintain or review. Record their SHA-256, source
commits, complete build commands, SBF build-tool versions, and whether this is
an upgrade between revisions or a comparison between implementations. If source
provenance is unavailable, state that explicitly. Do not identify the older
LiteSVM-bundled artifacts as current p-token builds.

## 2. Define the expected behavior before running

Use `examples/token-upgrade/manifest.json`. It declares Token program ID
`TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`, instruction discriminator `3`, two
distinct initialized 165-byte token accounts and one deterministic owner key.
Each instruction is nine bytes: discriminator plus a little-endian u64 amount.
All initial account lamports are synthetic local balances of 50,000,000.

Starting token balances are source `100` and destination `7`:

| Case ID | Change to input | Expected source / destination | Result code | Raw runtime error |
| --- | --- | --- | ---: | --- |
| `token/transfer` | Transfer 5 | 95 / 12 | 0 | null |
| `token/zero` | Transfer 0 | 100 / 7 | 0 | null |
| `token/full` | Transfer 100 | 0 / 107 | 0 | null |
| `token/insufficient` | Transfer 101 | 100 / 7; rollback | 1 | `InstructionError(0, Custom(1))` |
| `token/missing-signer` | Remove authority signer flag | 100 / 7; rollback | 34359738368 | `InstructionError(0, MissingRequiredSignature)` |
| `token/mint-mismatch` | Change destination mint | 100 / 7; rollback | 3 | `InstructionError(0, Custom(3))` |

The manifest checks complete account state, metadata and return data, not just
these balances. Expected return data is null for all six cases. No delegate,
multisig, Token-2022 extension, account alias, native-SOL reserve or CPI is used.
Separate mint creation and account initialization are not exercised.

Default candidate limits are 200,000 CU per case and zero increase over baseline.
Review and record an intended budget before execution. If the proposed change
needs a different contract, agree it explicitly and retain the original fixture.
Do not weaken expectations after a failure to manufacture a pass.

## 3. Run the selected artifact pair

Replace the two example paths below with your supplied artifacts. Run each block
from the extracted toolkit directory. All output directories must be new.

```sh
transfer_baseline='/absolute/path/to/before.so'
transfer_candidate='/absolute/path/to/after.so'
sha256sum "$transfer_baseline" "$transfer_candidate"

if python3 upgrade.py run \
  --manifest examples/token-upgrade/manifest.json \
  --baseline "$transfer_baseline" \
  --candidate "$transfer_candidate" \
  --output evidence/transfer-comparison; then
  transfer_comparison_exit=0
else
  transfer_comparison_exit=$?
fi
printf 'Comparison exit: %s\n' "$transfer_comparison_exit"
```

Record the exit code immediately: `0` means every selected expectation and budget
passed; `1` means a completed comparison found a failure; `2` means invalid input
or an execution/setup failure. A `2` requires diagnosis before any result claim.
Do not hide failures with `|| true` in CI.

Read `evidence/transfer-comparison/REPORT.md` and `report.json`, including exact
account-byte differences, raw errors and compute deltas. Validate consistency:

```sh
python3 upgrade.py verify --input evidence/transfer-comparison
```

`verify` can return `0` for internally consistent evidence whose comparison
**failed**. It checks the saved evidence, not whether the program passed the
expectations, and it does not authenticate execution origin.

## 4. Check a deliberately wrong expectation

After confirming the baseline satisfies `token/transfer`, make a separate
single-case manifest whose expected source amount is deliberately 96 instead
of 95. Do not change the actual input or the original manifest:

```python
import copy
import json
from pathlib import Path

source = Path("examples/token-upgrade/manifest.json")
manifest = json.loads(source.read_text())
fixture = copy.deepcopy(next(f for f in manifest["fixtures"]
                             if f["id"] == "token/transfer"))
assert fixture["expected"]["accounts"][0]["data"][64:72] == list((95).to_bytes(8, "little"))
fixture["expected"]["accounts"][0]["data"][64:72] = list((96).to_bytes(8, "little"))
manifest["fixtures"] = [fixture]
with Path("transfer-wrong-expectation.json").open("x") as output:
    json.dump(manifest, output, indent=2)
    output.write("\n")
```

Run this Python block with Python 3 in the toolkit directory. Compare the same
baseline file on both sides, so agreement cannot conceal a wrong expectation:

```sh
if python3 upgrade.py run \
  --manifest transfer-wrong-expectation.json \
  --baseline "$transfer_baseline" \
  --candidate "$transfer_baseline" \
  --output evidence/transfer-negative-control; then
  transfer_control_exit=0
else
  transfer_control_exit=$?
fi
test "$transfer_control_exit" -eq 1
python3 upgrade.py verify --input evidence/transfer-negative-control
```

Require `baseline_vs_expected` and `candidate_vs_expected` differences at
`accounts[0].data[64]`, observed 95 versus expected 96. The control remains a
failed comparison. Do not present the deliberately wrong expectation as a bug
in Token or p-token.

## 5. Replay the saved failure

Copy only the complete `evidence/transfer-negative-control` directory into a separate
location, preferably on another machine with the source toolkit and toolchain.
Do not supply the original `before.so`, `after.so` or original manifest path to
that environment. Set the saved evidence path and run:

```sh
transfer_evidence='/absolute/path/to/copied/transfer-negative-control'
python3 upgrade.py verify --input "$transfer_evidence"
if python3 upgrade.py replay \
  --input "$transfer_evidence" \
  --case token/transfer \
  --output evidence/transfer-replayed-control; then
  transfer_replay_exit=0
else
  transfer_replay_exit=$?
fi
test "$transfer_replay_exit" -eq 1
```

Require the same case ID, mismatch reasons, account-byte difference and preserved
artifact hashes. Compare the two reports' `results`; timestamps and runner
executable hashes may differ across rebuilds. Record the environment difference
and investigate different observations instead of assuming portability.

Keep the command, exit code, reports, toolchain versions and artifact hashes with
your test results. Investigate any unexpected state or compute difference against
the intended behavior before accepting a candidate build. Record which program
features are outside the fixture coverage.
