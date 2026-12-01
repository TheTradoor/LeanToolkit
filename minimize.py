"""Bounded, failure-preserving reduction of saved program-upgrade fixtures."""

from argparse import Namespace
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re

import check
import upgrade
from runtime_matrix import decode, integer

FORMAT = "lean-svm-check/upgrade-reduction-v1"


def size(fixture):
    return dict(
        accounts=len(fixture["accounts"]),
        program_accounts=len(fixture["program_accounts"]),
        instruction_bytes=len(fixture["data"]),
        account_bytes=sum(len(a["data"]) for a in fixture["accounts"]),
        nonzero_instruction_bytes=sum(v != 0 for v in fixture["data"]),
        instruction_byte_sum=sum(fixture["data"]),
    )


def score(fixture):
    s = size(fixture)
    return (s["accounts"] + s["program_accounts"],
            s["instruction_bytes"] + s["account_bytes"],
            s["nonzero_instruction_bytes"], s["instruction_byte_sum"])


def signature(result, fixture):
    """Pin mismatched values and stable account IDs, plus both raw error outcomes."""
    if result["passed"]:
        raise ValueError("only failed comparisons can be minimized")

    def stable(diff):
        value = deepcopy(diff)
        match = re.match(r"accounts\[(\d+)\](.*)", value["path"])
        if match:
            value["path"] = "accounts[" + fixture["accounts"][int(match[1])]["id"] + "]" + match[2]
        return value

    return dict(
        reasons=result["reasons"],
        differences={k: [stable(d) for d in v] for k, v in result["differences"].items()},
        outcomes={name: {k: result[name][k] for k in ("code", "runtime_error", "return_data")}
                  for name in ("baseline", "candidate")},
        intentional_behavior_change=result["intentional_behavior_change"],
    )


def expectations(fixture):
    return [fixture[k] for k in ("expected", "candidate_expected") if k in fixture]


def candidates(fixture):
    """Project only unchanged suffixes/accounts; never infer a new expected value."""
    # Removing an account also removes its expectation. Only pass-through
    # accounts qualify; the preserved signature must still cover every mismatch.
    for i in reversed(range(len(fixture["accounts"]))):
        if all(e["accounts"][i] == fixture["accounts"][i] for e in expectations(fixture)):
            value = deepcopy(fixture)
            del value["accounts"][i]
            for e in expectations(value):
                del e["accounts"][i]
            yield f"remove account {fixture['accounts'][i]['id']}", value
    for i in reversed(range(len(fixture["program_accounts"]))):
        value = deepcopy(fixture)
        del value["program_accounts"][i]
        yield f"remove program meta {i}", value
    for end in cuts(len(fixture["data"])):
        value = deepcopy(fixture)
        value["data"] = value["data"][:end]
        yield f"truncate instruction to {end}", value
    for i, account in enumerate(fixture["accounts"]):
        for end in cuts(len(account["data"])):
            if not all(e["accounts"][i]["data"][end:] == account["data"][end:]
                       for e in expectations(fixture)):
                continue
            value = deepcopy(fixture)
            value["accounts"][i]["data"] = account["data"][:end]
            for e in expectations(value):
                e["accounts"][i]["data"] = e["accounts"][i]["data"][:end]
            yield f"truncate account {account['id']} to {end}", value
    for i, byte in enumerate(fixture["data"]):
        if byte:
            value = deepcopy(fixture)
            value["data"][i] = 0
            yield f"zero instruction byte {i}", value


def cuts(length):
    # A logarithmic suffix search rather than thousands of one-byte VM runs.
    result = []
    end = 0
    while end < length:
        result.append(end)
        end += max(1, (length - end) // 2)
    return result


def validate_projection(original, reduced):
    """Check the entire reduction against the original supplied expectations."""
    if set(original) != set(reduced):
        raise ValueError("fixture contract fields changed")
    mutable = {"data", "accounts", "program_accounts", "expected", "candidate_expected"}
    if any(original[k] != reduced[k] for k in original.keys() - mutable):
        raise ValueError("identity or compute budgets changed")
    if len(reduced["data"]) > len(original["data"]) or any(
        b not in (a, 0) for a, b in zip(original["data"], reduced["data"])
    ):
        raise ValueError("instruction is not a shortened/zeroed prefix")
    metas = iter(original["program_accounts"])
    if any(not any(a == b for a in metas) for b in reduced["program_accounts"]):
        raise ValueError("program metas reordered or added")
    remaining = [a["id"] for a in reduced["accounts"]]
    if remaining != [a["id"] for a in original["accounts"] if a["id"] in remaining]:
        raise ValueError("accounts reordered or added")
    for old_e, new_e in zip(expectations(original), expectations(reduced)):
        projected = deepcopy(old_e)
        projected["accounts"] = []
        for i, before in enumerate(original["accounts"]):
            expected = old_e["accounts"][i]
            if before["id"] not in remaining:
                if before != expected:
                    raise ValueError("cannot remove an account with expected changes")
                continue
            after = reduced["accounts"][remaining.index(before["id"])]
            end = len(after["data"])
            if end > len(before["data"]) or after != before | {"data": before["data"][:end]}:
                raise ValueError("account input changed beyond suffix removal")
            if before["data"][end:] != expected["data"][end:]:
                raise ValueError("cannot remove an expected state change")
            projected["accounts"].append(expected | {"data": expected["data"][:end]})
        if projected != new_e:
            raise ValueError("expected values were changed")


def search(fixture, target, evaluate, max_trials):
    """Greedy deterministic search; any operational error aborts the operation."""
    integer(max_trials, 1, 2048, "trial budget")
    best = deepcopy(fixture)
    attempts = []
    seen = set()
    while True:
        changed = False
        for operation, trial in candidates(best):
            identity = json.dumps(trial, sort_keys=True, separators=(",", ":"))
            if identity in seen:
                continue
            if len(attempts) == max_trials:
                return best, attempts, "trial_budget"
            seen.add(identity)
            validate_projection(fixture, trial)
            if score(trial) >= score(best):
                raise RuntimeError("non-decreasing reduction")
            result = evaluate(trial, len(attempts) + 1)
            accepted = not result["passed"] and signature(result, trial) == target
            attempts.append(dict(number=len(attempts) + 1, operation=operation,
                                 accepted=accepted, size=size(trial)))
            if accepted:
                best = trial
                changed = True
                break
        if not changed:
            return best, attempts, "search_exhausted"


def verify_reduction(directory):
    """Validate the saved audit trail; checksums do not authenticate its origin."""
    directory = Path(directory).resolve()
    report = decode(upgrade.read_file(directory / "reduction.json"))
    if report.get("format") != FORMAT or report.get("status") != "reproduced":
        raise ValueError("unsupported or incomplete reduction")
    original, manifest = upgrade.verify_evidence(directory / "original")
    if len(manifest["fixtures"]) != 1:
        raise ValueError("expected one original case")
    fixture = manifest["fixtures"][0]
    target = signature(original["results"][0], fixture)
    if report["case"] != fixture["id"] or report["runner_sha256"] != original["runner_sha256"]:
        raise ValueError("reduction identity or runner differs")
    if report["source_sha256"] != original["source_sha256"]:
        raise ValueError("reduction source inventory differs")
    expected_reports = {"original/report.json", "replay/report.json"}
    best = fixture
    best_result = original["results"][0]
    for i, attempt in enumerate(report["attempts"], 1):
        if attempt["number"] != i or type(attempt["accepted"]) is not bool:
            raise ValueError("invalid trial order or acceptance")
        relative = f"trials/{i:04d}/report.json"
        expected_reports.add(relative)
        trial_report, trial_manifest = upgrade.verify_evidence(directory / f"trials/{i:04d}")
        trial = trial_manifest["fixtures"][0]
        if trial_manifest != manifest | {"fixtures": [trial]}:
            raise ValueError("trial program/dependency contract changed")
        validate_projection(fixture, trial)
        if score(trial) >= score(best) or attempt["size"] != size(trial):
            raise ValueError("trial size is invalid")
        row = trial_report["results"][0]
        accepted = not row["passed"] and signature(row, trial) == target
        if accepted != attempt["accepted"]:
            raise ValueError("trial acceptance differs from evidence")
        if accepted:
            best, best_result = trial, row
        for name in ("baseline.so", "candidate.so", *[d["binary"] for d in manifest["dependencies"]]):
            if original["artifact_sha256"][name] != trial_report["artifact_sha256"][name]:
                raise ValueError("trial program bytes changed")
        if original["runner_sha256"] != trial_report["runner_sha256"]:
            raise ValueError("trial runner changed")
        if original["source_sha256"] != trial_report["source_sha256"]:
            raise ValueError("trial sources changed")
    replay, replay_manifest = upgrade.verify_evidence(directory / "replay")
    if replay_manifest != manifest | {"fixtures": [best]} or replay["results"] != [best_result]:
        raise ValueError("final independent replay differs")
    for name in ("baseline.so", "candidate.so", *[d["binary"] for d in manifest["dependencies"]]):
        if original["artifact_sha256"][name] != replay["artifact_sha256"][name]:
            raise ValueError("replay program bytes changed")
    if replay["runner_sha256"] != original["runner_sha256"]:
        raise ValueError("replay runner changed")
    if replay["source_sha256"] != original["source_sha256"]:
        raise ValueError("replay sources changed")
    if (report["signature"] != target or report["before"] != size(fixture)
            or report["after"] != size(best) or report["reduced"] != (score(best) < score(fixture))):
        raise ValueError("reduction summary differs")
    integer(report["max_trials"], 1, 2048, "trial budget")
    if len(report["attempts"]) > report["max_trials"] or report["stop_reason"] not in ("trial_budget", "search_exhausted"):
        raise ValueError("invalid stop reason or trial count")
    if report["stop_reason"] == "trial_budget" and len(report["attempts"]) != report["max_trials"]:
        raise ValueError("trial budget was not exhausted")
    if set(report["report_sha256"]) != expected_reports:
        raise ValueError("incomplete trial checksums")
    for name, digest in report["report_sha256"].items():
        if check.digest(directory / name) != digest:
            raise ValueError(f"reduction report checksum mismatch: {name}")
    return report


def minimize(args):
    integer(args.max_trials, 1, 2048, "trial budget")
    source = Path(args.input).resolve()
    saved, manifest = upgrade.verify_evidence(source)
    selected = [f for f in manifest["fixtures"] if f["id"] == args.case]
    if len(selected) != 1:
        raise ValueError("unknown case")
    fixture = deepcopy(selected[0])
    saved_result = next(r for r in saved["results"] if r["id"] == args.case)
    target = signature(saved_result, fixture)
    out = Path(args.output).resolve()
    if source == out or source in out.parents:
        raise ValueError("reduction output must be outside original evidence")
    out.mkdir(parents=True, exist_ok=False)
    sources = upgrade.source_hashes()
    runner = check.build_runner(check.SBPF_V3_REVISION, "program-runner", out)
    runner_hash = check.digest(runner)

    def execute(path, destination):
        status = upgrade.run(Namespace(manifest=path, baseline=source / "baseline.so",
                                       candidate=source / "candidate.so", case=None,
                                       output=destination), runner=runner)
        if status not in (0, 1):
            raise RuntimeError("trial did not complete")
        return upgrade.verify_evidence(destination)[0]["results"][0]

    # Replay from the saved manifest first, without trusting claimed observations.
    initial_args = Namespace(manifest=source / "manifest.json", baseline=source / "baseline.so",
                             candidate=source / "candidate.so", case=args.case, output=out / "original")
    upgrade.run(initial_args, runner=runner)
    original, local_manifest = upgrade.verify_evidence(out / "original")
    if original["results"] != [saved_result]:
        raise RuntimeError("original failure does not reproduce exactly; reduction aborted")
    # Trial manifests live next to their immutable dependency copies.
    inputs = out / "inputs"
    inputs.mkdir()
    for d in local_manifest["dependencies"]:
        (inputs / d["binary"]).write_bytes(upgrade.read_file(out / "original" / d["binary"]))

    def evaluate(trial, number):
        value = local_manifest | {"fixtures": [trial]}
        upgrade.validate_manifest(value)
        path = inputs / f"{number:04d}.json"
        check.json_write(path, value)
        return execute(path, out / "trials" / f"{number:04d}")

    best, attempts, stop = search(fixture, target, evaluate, args.max_trials)
    check.json_write(inputs / "final.json", local_manifest | {"fixtures": [best]})
    execute(inputs / "final.json", out / "replay")
    if sources != upgrade.source_hashes() or runner_hash != check.digest(runner):
        raise RuntimeError("reducer sources or runner changed during execution")
    report_paths = ["original/report.json", "replay/report.json"] + [
        f"trials/{a['number']:04d}/report.json" for a in attempts]
    report = dict(
        format=FORMAT, status="reproduced", created_at=datetime.now(timezone.utc).isoformat(),
        original_report_sha256=check.digest(source / "report.json"), case=args.case,
        source_sha256=sources, runner_sha256=runner_hash, signature=target,
        before=size(fixture), after=size(best), reduced=score(best) < score(fixture),
        attempts=attempts, max_trials=args.max_trials, stop_reason=stop,
        report_sha256={p: check.digest(out / p) for p in report_paths},
        scope="Greedy bounded projection/zeroing; no global minimality claim. Original expected values, errors, budgets and program bytes remain fixed. Only unchanged accounts/suffixes can be projected away. Final failure independently re-executed.",
    )
    check.json_write(out / "reduction.json", report)
    verify_reduction(out)
    (out / "REDUCTION.md").write_text(
        "# Failure reduction\n\n"
        f"Case: `{args.case}`. Failure independently reproduced. Reduced: {report['reduced']}.\n\n"
        "| Input | Before | After |\n| --- | ---: | ---: |\n" +
        "".join(f"| {k.replace('_', ' ')} | {v} | {report['after'][k]} |\n" for k, v in report["before"].items()) +
        f"\n{len(attempts)} trials; stopped at `{stop}`. Global minimality is not established.\n\n"
        "`replay/` is a standalone failed upgrade evidence directory. Use `upgrade.py replay` on it without the original inputs. "
        "Use `upgrade.py verify-reduction` on this directory to validate the complete trial history.\n\n"
        "Minimize exits 0 when reduction and replay finish, even if nothing can be removed. The replayed program comparison still fails (exit 1).\n"
    )
    print(json.dumps({k: report[k] for k in ("status", "reduced", "before", "after", "stop_reason")}, indent=2))
    return 0
