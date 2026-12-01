#!/usr/bin/env python3
"""Publish actual, reproducible SPL Token probes from LeanToolkit's pinned VM.

No transactions are sent to a cluster. Live counters advance only after execution
and comparison. The HTTP publisher may be omitted for an offline verification.
"""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
import upgrade
import lean_checker
from scripts.token_upgrade_fixtures import manifest, u64

FORMAT = "leantoolkit-live-v1"
NAMES = ("spl_token-3.5.0.so", "pinocchio_token_program.so")
KINDS = ("transfer", "zero", "full", "insufficient", "missing-signer", "mint-mismatch")


def utc():
    return datetime.now(timezone.utc).isoformat()


def digest_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def fingerprint(fixture):
    return digest_json({k: v for k, v in fixture.items() if k != "id"})


def generated_fixtures(seed, round_number):
    """Six independently calculated transfers, with deterministic u64 bounds."""
    rng = random.Random(f"{seed}:{round_number}")
    fixtures = manifest()["fixtures"]
    for kind, fixture in zip(KINDS, fixtures):
        source = rng.randrange(1, (1 << 63))
        destination = rng.randrange(0, (1 << 63))
        amount = rng.randrange(1, source + 1)
        if kind == "zero": amount = 0
        if kind == "full": amount = source
        if kind == "insufficient": amount = source + 1
        fixture["accounts"][0]["data"][64:72] = u64(source)
        fixture["accounts"][1]["data"][64:72] = u64(destination)
        fixture["data"] = [3] + u64(amount)
        fixture["expected"]["accounts"] = deepcopy(fixture["accounts"])
        if fixture["expected"]["code"] == 0:
            fixture["expected"]["accounts"][0]["data"][64:72] = u64(source - amount)
            fixture["expected"]["accounts"][1]["data"][64:72] = u64(destination + amount)
        fixture["id"] = f"seeded/{round_number}/{kind}"
    upgrade.validate_manifest(manifest() | {"fixtures": fixtures})
    return fixtures


def load_programs(output):
    """Verify the crate archive against Cargo.lock before copying either ELF."""
    locked = tomllib.loads((check.ROOT / "runner-v3/Cargo.lock").read_text())
    checksum = next(p["checksum"] for p in locked["package"] if p["name"] == "litesvm" and p["version"] == "0.18.2")
    cargo_home = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
    archives = list((cargo_home / "registry/cache").glob("*/litesvm-0.18.2.crate"))
    archive = next((p for p in archives if check.digest(p) == checksum), None)
    if archive is None:
        raise RuntimeError("The locked LiteSVM crate archive is missing or has a different hash")
    programs = {}
    with tarfile.open(archive, "r:gz") as tar:
        for role, name in zip(("baseline", "candidate"), NAMES):
            stream = tar.extractfile(f"litesvm-0.18.2/src/programs/elf/{name}")
            if stream is None: raise RuntimeError("Missing pinned program binary")
            path = output / name
            path.write_bytes(stream.read())
            programs[role] = path
    provenance = {"runtime": "LiteSVM 0.18.2", "crate_sha256": checksum,
                  "programs": {k: {"name": p.name, "sha256": check.digest(p)} for k, p in programs.items()}}
    return programs, provenance


def execute(fixture, runner, programs):
    """Two fresh signed local transactions, then the project's existing comparator."""
    probe = manifest() | {"fixtures": [deepcopy(fixture)]}
    upgrade.validate_manifest(probe)
    observations = {}
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="leantoolkit-probe-") as directory:
        root = Path(directory)
        (root / "fixture.jsonl").write_text(json.dumps({k: fixture[k] for k in ("id", "data", "accounts", "program_accounts")} | {"program_id": probe["program_id"]}) + "\n")
        for role, binary in programs.items():
            registry = root / f"{role}.json"
            registry.write_text(json.dumps([{"address": probe["program_id"], "binary": str(binary)}]))
            process = subprocess.run([str(runner), str(registry), str(root / "fixture.jsonl")], capture_output=True, text=True, timeout=25, check=True)
            observations[role] = [json.loads(line) for line in process.stdout.splitlines() if line]
    result = upgrade.compare(probe, observations["baseline"], observations["candidate"])[0]
    return {"manifest": probe, "result": result, "duration_ms": round((time.monotonic() - started) * 1000, 2),
            "input_sha256": fingerprint(fixture)}


class Publisher:
    def __init__(self, endpoint, token, output):
        if endpoint and endpoint != "https://leantoolkit.bollish-eth.chatgpt.site/api/live/ingest":
            raise ValueError("Publisher only sends the Site service credential to the configured LeanToolkit Site")
        if endpoint and not token: raise ValueError("LEANTOOLKIT_SITE_TOKEN is required for publishing")
        self.endpoint, self.token, self.output = endpoint, token, output

    def send(self, value):
        body = json.dumps(value, separators=(",", ":")).encode()
        if self.endpoint:
            for attempt in range(4):
                try:
                    request = Request(self.endpoint, data=body, headers={"content-type": "application/json", "OAI-Sites-Authorization": "Bearer " + self.token, "X-LeanToolkit-Publisher": "Bearer " + self.token}, method="POST")
                    # Do not follow redirects while carrying a service credential.
                    from urllib.request import build_opener, HTTPRedirectHandler
                    class NoRedirect(HTTPRedirectHandler):
                        def redirect_request(self, req, fp, code, msg, headers, newurl): return None
                    with build_opener(NoRedirect).open(request, timeout=15) as response:
                        result = json.loads(response.read())
                        if result.get("accepted") is not True: raise RuntimeError("Publisher rejected update")
                    break
                except Exception:
                    if attempt == 3: raise RuntimeError("Live publisher unavailable after four attempts") from None
                    time.sleep(2 ** attempt)
        with (self.output / "events.jsonl").open("a") as stream:
            stream.write(body.decode() + "\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--runner", type=Path, default=check.ROOT / "runner-v3/target/release/program-runner")
    p.add_argument("--minutes", type=float, default=50)
    p.add_argument("--interval", type=float, default=30)
    p.add_argument("--rounds", type=int)
    p.add_argument("--seed", default=None)
    p.add_argument("--publish", action="store_true")
    p.add_argument("--replay-evidence", type=Path)
    args = p.parse_args()
    if not (0 < args.minutes <= 55 and 10 <= args.interval <= 300): raise ValueError("Run bounds exceeded")
    if args.rounds is not None and not 1 <= args.rounds <= 200: raise ValueError("Round bounds exceeded")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    runner = args.runner.resolve()
    if not runner.is_file(): raise ValueError("Build the pinned program-runner first")
    programs, provenance = load_programs(output)
    if args.replay_evidence:
        original = json.loads(args.replay_evidence.read_text())
        evidence = original.get("evidence", original)
        repeated = execute(evidence["manifest"]["fixtures"][0], runner, programs)
        if repeated["result"] != evidence["result"]: raise RuntimeError("Replay differs from saved execution")
        (output / "replay.json").write_text(json.dumps(repeated, indent=2) + "\n")
        print("Exact replay matched saved observations")
        return
    run_id = f"gha-{os.environ['GITHUB_RUN_ID']}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}" if os.environ.get("GITHUB_RUN_ID") else "local-" + secrets.token_hex(8)
    commit = os.environ.get("GITHUB_SHA") or subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=check.ROOT, text=True).strip()
    seed = args.seed or secrets.token_hex(16)
    run_url = f"https://github.com/TheTradoor/LeanToolkit/actions/runs/{os.environ['GITHUB_RUN_ID']}" if os.environ.get("GITHUB_RUN_ID") else None
    publisher = Publisher("https://leantoolkit.bollish-eth.chatgpt.site/api/live/ingest" if args.publish else None, os.environ.get("LEANTOOLKIT_SITE_TOKEN"), output)
    state = {"format": FORMAT, "run_id": run_id, "sequence": 0, "state": "running", "started_at": utc(), "updated_at": utc(),
             "source_commit": commit, "run_url": run_url, "seed": seed, "completed": 0, "passed": 0, "mismatches": 0,
             "unique_inputs": 0, "controls_checked": 0, "controls_failed": 0, "round": 0, "round_completed": 0, "round_total": 12,
             "provenance": provenance | {"verdict_engine": lean_checker.identity(), "runner_sha256": check.digest(runner), "source_sha256": upgrade.source_hashes() | {"scripts/live_validation.py": check.digest(Path(__file__))}}}
    seen = set()
    def emit(event=None):
        state["sequence"] += 1
        state["updated_at"] = utc()
        publisher.send(state | {"event": event})
    emit()
    started = time.monotonic()
    failed = False
    try:
        while time.monotonic() - started < args.minutes * 60:
            round_started = time.monotonic()
            state["round"] += 1
            state["round_completed"] = 0
            fixtures = manifest()["fixtures"] + generated_fixtures(seed, state["round"])
            emit()
            for fixture in fixtures:
                evidence = execute(fixture, runner, programs)
                seen.add(evidence["input_sha256"])
                passed = evidence["result"]["passed"]
                state["completed"] += 1
                state["passed" if passed else "mismatches"] += 1
                state["unique_inputs"] = len(seen)
                state["round_completed"] += 1
                emit({"kind": "probe", "case_id": fixture["id"], "passed": passed, "evidence": evidence})
            # A deliberately wrong expected balance must fail both binary checks.
            wrong = deepcopy(fixtures[0])
            wrong["id"] = "control/wrong-expected-balance"
            wrong["expected"]["accounts"][1]["data"][64] ^= 1
            control = execute(wrong, runner, programs)
            detected = set(control["result"]["reasons"]) == {"baseline_vs_expected", "candidate_vs_expected"}
            state["controls_checked"] += 1
            state["controls_failed"] += int(not detected)
            emit({"kind": "control", "case_id": wrong["id"], "passed": detected, "evidence": control})
            print(f"Round {state['round']}: {state['completed']} executed, {state['mismatches']} unexpected mismatches, {state['unique_inputs']} distinct inputs", flush=True)
            if args.rounds and state["round"] >= args.rounds: break
            deadline = min(started + args.minutes * 60, round_started + args.interval)
            while time.monotonic() < deadline:
                time.sleep(min(10, max(0, deadline - time.monotonic())))
                emit()
    except (Exception, KeyboardInterrupt):
        failed = True
        state["state"] = "error"
        try: emit()
        except Exception: pass
        raise
    finally:
        (output / "summary.json").write_text(json.dumps(state, indent=2) + "\n")
    if not failed:
        state["state"] = "completed"
        emit()
        (output / "summary.json").write_text(json.dumps(state, indent=2) + "\n")
    if state["mismatches"] or state["controls_failed"]: raise SystemExit(1)


if __name__ == "__main__":
    main()
