# Live token validation

The live panel reports **executed SPL Token transfer probe pairs** from the existing
LeanToolkit `program-runner` and `upgrade.compare` implementation. It is separate
from the recorded 1,225-case Lean/sBPF v3 evaluation. These token probes do not
exercise the Lean compiler or establish compatibility of all token instructions.

Every round executes the six fixed transfer fixtures and six deterministic seeded
variants. Each fixture runs once against SPL Token 3.5.0 and once against the
Pinocchio Token artifact, in fresh LiteSVM 0.18.2 instances. Both ELF files are
extracted from the exact crate archive whose checksum appears in `Cargo.lock`.
Initial balances, expected state, rollback, errors and compute budgets use the
existing upgrade comparison contract. No on-chain transaction or upgrade occurs.

A thirteenth probe deliberately changes an expected balance. Its two expected
mismatches must both be detected. This control is reported separately; it is not
a newly discovered bug and does not increase the unexpected mismatch counter.

## Counter meanings

- Completed: positive-contract probe pairs actually executed in the current run,
  including expected transaction failures whose state/error contracts match.
- Distinct inputs: SHA-256 fingerprints of complete fixture inputs and expectations,
  excluding the display ID, within the current run. Repeated fixed cases do not
  increase this count. This is not a global unique-case or coverage percentage.
- Unexpected mismatches: probe pairs that fail the existing comparison contract.
- Negative controls checked / failed detection: separate control totals.
- Cumulative executions: sum of persisted run counters, never a browser timer.
- Mainnet slot: independent finalized Solana public-RPC context, sampled every
  five seconds. The Solana public endpoint has a PublicNode fallback; responses
  identify the successful source. Failed refreshes preserve an explicitly stale
  observation or report unavailability. It is not a block validated by LeanToolkit.

The UI polls execution state every 2.5 seconds. A missing heartbeat becomes stale
after 75 seconds. Counters retain the last observed values. Hidden tabs suspend
polling and fetch fresh state on return. No count is extrapolated between updates.

## Scheduling and evidence

The workflow starts hourly at minute 7 and runs bounded rounds for 50 minutes.
Preparation, job queues, host outages, GitHub schedule delays, and gaps between
runs are possible. This is a scheduled validation service, not an always-on
validator. A completed run displays “Between runs”; an interrupted run displays
“Heartbeat lost” or “Runner error”. GitHub can disable scheduled workflows after
60 days without repository activity.

The last 120 case evidence records are retained in the live API window. The full
JSONL event stream and both binary artifacts are uploaded at the end of each run,
including failed runs, with three-day artifact retention. If a case has left the
live window, use its GitHub run artifact. Artifacts are unavailable until uploaded.
Artifacts retain source/runner/binary hashes, seeds, fixtures, both observations,
comparison results and execution duration. SHA-256 and authenticated publishing
establish recorded provenance, not remote attestation or a correctness proof.

## Run and reproduce

Current probes use the [Lean verdict checker](LEAN_CHECKER.md). Install Lean
4.36.0 and build/audit it before starting. The publisher workflow installs the
checksum-pinned toolchain and records the checker identity in run provenance.

```sh
python3 lean_checker.py build
cargo +1.97.1 build --locked --release --manifest-path runner-v3/Cargo.toml --bin program-runner
python3 scripts/live_validation.py --rounds 1 --seed example-seed --output artifacts/local-check
python3 -m unittest tests.test_live_validation -v
node --test web/tests/live-api.test.mjs
```

Node.js 24 is used for the SQLite-backed API tests. The Python command can run
offline once the locked crate archive, runner and audited Lean checker are present. Save one complete
API evidence JSON or an event's `event` object from `events.jsonl`, then replay it:

```sh
python3 scripts/live_validation.py --replay-evidence case.json --output artifacts/replay
```

Replay checks equality of the full saved comparison result, including both VM
observations and compute usage. The generated fixture expectation math is also
covered by independent boundary/rollback tests.

## Publisher and backend

`web/live/api.mjs` and `web/live/schema.sql` contain the deployed API and D1 schema.
The hosting adapter supplies the D1 binding to `status`, `ingest`, and `evidence`,
and routes `network` independently. API paths are `/api/live/status`,
`/api/live/ingest`, `/api/live/network`, and `/api/live/evidence/:id`.

Configure `LEANTOOLKIT_SITE_TOKEN` as a GitHub Actions secret and the same value
as the backend `LIVE_INGEST_KEY` secret. The service token is sent only to the
fixed LeanToolkit Site origin, in `OAI-Sites-Authorization` and
`X-LeanToolkit-Publisher` headers. HTTP redirects are refused. Never place this
value in source, artifacts, frontend code, logs or a public issue. A missing key
fails closed. The backend also rejects browser-identity writes, limits body
size, validates timestamps/provenance/counter relationships, prevents counter
regression, and deduplicates retries by run identity and sequence. Its separate
publisher-key check remains mandatory if the site's audience changes later.

The workflow uses only a standard runner on this public repository and never
runs the publisher on fork/PR code. Repository write access must be treated as
publisher trust: a maintainer who can change a secret-bearing workflow controls
its execution. The browser never receives the publishing secret.
