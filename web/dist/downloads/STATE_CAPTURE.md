# Capture state for an offline upgrade comparison

`upgrade.py capture` retrieves declared accounts and deployed program binaries
from a Solana RPC endpoint, then produces a self-contained upgrade input folder.
It copies a supplied candidate binary and keeps the developer's explicit
expectations. It never derives expected behavior by running the baseline.

Capture needs Python 3.12+ and RPC access. Comparison and replay additionally need
the Lean/Rust/C toolchain in [PROGRAM_UPGRADES.md](PROGRAM_UPGRADES.md). Once that
toolchain and the locked Cargo dependencies are installed, replay needs no RPC.

## Workflow

Set `LEANTOOLKIT_RPC_URL` in your environment to your RPC endpoint. HTTPS is
required except for loopback HTTP. Authenticated endpoint URLs are not written
to the capture files or printed in RPC errors. No transaction is submitted.

```sh
python3 upgrade.py capture \
  --request examples/state-capture/request.json \
  --candidate path/to/candidate.so \
  --output evidence/captured

python3 upgrade.py verify-capture --input evidence/captured

python3 upgrade.py run \
  --manifest evidence/captured/manifest.json \
  --baseline evidence/captured/baseline.so \
  --candidate evidence/captured/candidate.so \
  --output evidence/comparison

# For a failed comparison, use its fixture ID:
python3 upgrade.py minimize --input evidence/comparison \
  --case CASE_ID --output evidence/reduced

CARGO_NET_OFFLINE=true python3 upgrade.py replay \
  --input evidence/reduced/replay --output evidence/offline-replay
```

Capture and verification exit `0` on completion and `2` for invalid input or an
operational error. A comparison or replay that reproduces a failure exits `1`.
The output directory must not already exist. Failed captures do not publish a
partial output directory.

## Request contract

The root contains `format: "lean-svm-check/capture-request-v1"`, a base58
`program_id`, explicitly listed base58 `dependencies`, `commitment` (`finalized`
or `confirmed`), and one `fixture`. Optional `expected_genesis_hash` rejects the
wrong cluster. Optional `min_context_slot` is a lower bound, not a request for
an exact historical slot.

The fixture declares an `id`, instruction `data` as bytes, ordered `accounts`,
ordered `program_accounts`, and `expected`. Data-account entries have `id`,
base58 `address`, `signer` and `writable`. As in the existing runner, program
metas follow all data-account metas. A program meta must name a declared
dependency. Signers must be in the three public test-key catalog; arbitrary
wallet signers and implicit address remapping are rejected.

Each expectation contains `code`, `runtime_error`, `return_data`, and an
`accounts` list declaring every input account ID in the same order. For example:

```json
{
  "code": 0,
  "runtime_error": null,
  "return_data": null,
  "accounts": [
    {"id": "state", "data": [15, 0, 0, 0, 0, 0, 0, 0]},
    {"id": "authority"}
  ]
}
```

An entry containing only `id` explicitly requires that account to stay unchanged.
Optional `data`, `lamports` and base58 `owner` replace the corresponding expected
fields; other fields retain the captured value. This is a whole-data replacement,
not a byte patch. Account resizing is unsupported. A non-null `return_data` has
a base58 `program_id` and a nonempty byte array `data`.

Optional `candidate_expected` follows the same contract and does not relax the
baseline expectation. Existing `max_compute_increase` and `max_compute_units`
budgets apply unchanged. Initial balances are preserved exactly, from `1` through
`u64::MAX`; LiteSVM's normal transaction/rent checks remain enabled. The runner
requires accounts to remain present after execution. Capturing a valid account
does not guarantee the supplied local transaction can execute it successfully.

## State and dependency consistency

The capture makes three requests:

1. `getGenesisHash`, checked against the requested cluster when provided.
2. `getMultipleAccounts` for the entrypoint and declared dependency programs,
   used only to discover upgradeable-loader ProgramData addresses.
3. One `getMultipleAccounts` request for every data account, program account and
   discovered ProgramData account. Its `minContextSlot` is the discovery slot.

Only the final response supplies executable bytes and fixture state. All selected
accounts therefore share that response's context; discovery state is excluded.
The final program pointers and loader ownership must still match discovery, or
capture fails. This is the RPC node's reported state, not a cryptographic state
proof. `minContextSlot` alone does not make separate requests atomic.

Supported programs use legacy BPF loader v1/v2 or upgradeable loader v3. Loader
v3 ProgramData bytes are extracted after the fixed 45-byte metadata header. The
full raw account is retained, including deployment slot and upgrade authority.
ELF inputs must declare sBPF v0 or v3; the execution loader performs further ELF
validation. Loader v4, native programs, implicit CPI discovery, account aliases
and unknown dependency programs are outside this version.

Bounds: one fixture, 32 data accounts, eight dependencies, 4 KiB per fixture data
account, 1 KiB instruction data, 10 MiB per program binary, and 64 MiB per saved
RPC transcript. Larger inputs fail rather than being silently truncated.

## Saved files and verification

The folder includes `request.json`, `rpc.json` (three request/response exchanges),
`capture.json`, `manifest.json`, `baseline.so`, `candidate.so`, and any
`dependency-N.so` files. The report records cluster identity, contexts, program
linkage, deployment metadata and SHA-256 hashes. The RPC URL is omitted.

`verify-capture` reconstructs the manifest, dependency binaries and metadata
from the saved request and RPC responses, then checks the inventory and hashes.
A modified manifest or binary still fails if its checksum alone is recomputed.
This establishes internal consistency. It cannot authenticate the RPC provider,
source code, timestamp, or the person who produced a transcript.

To import an existing transcript, replace RPC access with
`--rpc-recording path/to/rpc.json`. The output is explicitly marked `recording`.
No live-network provenance is inferred from an imported file.

## Executed evidence, 1 December 2026 UTC

- A read-only mainnet RPC capture at slot `476082549` retrieved the SPL Token
  program and native mint. Its `GetAccountDataSize` instruction returned 165
  bytes in both the captured deployed binary and the supplied SPL Token 3.5.0
  artifact from the locked LiteSVM 0.18.2 crate. Independent offline replay
  matched the complete saved observations. This tests one instruction, not
  complete token compatibility or historical replay.
- A controlled local RPC fixture service supplied a compiled Lean regression
  case. The service was stopped before VM execution. Capture, comparison,
  reduction and separately copied offline replay preserved the same defect:
  16 instead of 15. Inputs reduced from three accounts / 254 bytes to two
  accounts / 40 bytes. This service is a test fixture, not a public cluster.
- A second controlled capture retrieved a real caller/callee pair. Actual CPI
  execution and offline replay passed with an unchanged captured dependency and
  exact initial balances of 2,000,000 and 2,000,000,000 lamports.

The v3 CI gate repeats both controlled-service tests with freshly built program
artifacts. Public RPC availability is not a CI dependency. No independent
developer adoption, on-chain upgrade or new upstream bug is claimed.

## Runtime boundary

The local VM uses its pinned default feature set, sysvars, clock and rent epoch
handling. Captured rent epochs remain in RPC evidence; the runner sets them to
zero. Cluster sysvars, feature activation state, loader lifecycle and transaction
history are not restored. Select cases whose behavior fits that scope.

References: [getMultipleAccounts](https://solana.com/developers/docs/rpc/http/getmultipleaccounts)
and the [loader-v3 state layout](https://docs.rs/crate/solana-loader-v3-interface/9.0.0/source/src/state.rs).
