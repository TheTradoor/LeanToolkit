#!/usr/bin/env python3
"""Exercise real token binaries, a compiled behavior regression, budgets, and standalone replay."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tarfile
import tomllib
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check, upgrade
from scripts.token_upgrade_fixtures import manifest as token_manifest
from scripts.cpi_fixtures import account, u64


def execute(manifest, baseline, candidate, output, expected_exit):
    r = subprocess.run(
        [
            sys.executable,
            str(check.ROOT / "upgrade.py"),
            "run",
            "--manifest",
            str(manifest),
            "--baseline",
            str(baseline),
            "--candidate",
            str(candidate),
            "--output",
            str(output),
        ],
        cwd=check.ROOT,
        timeout=1800,
        check=False,
    )
    if r.returncode != expected_exit:
        raise RuntimeError(
            f"upgrade: expected exit {expected_exit}, got {r.returncode}"
        )
    return upgrade.verify_evidence(output)[0]


def replay(source, output, case, expected_exit):
    r = subprocess.run(
        [
            sys.executable,
            str(check.ROOT / "upgrade.py"),
            "replay",
            "--input",
            str(source),
            "--case",
            case,
            "--output",
            str(output),
        ],
        cwd=check.ROOT,
        timeout=1800,
        check=False,
    )
    if r.returncode != expected_exit:
        raise RuntimeError("replay exit differs")
    original, _ = upgrade.verify_evidence(source)
    report, _ = upgrade.verify_evidence(output)
    if report["results"] != [r for r in original["results"] if r["id"] == case]:
        raise RuntimeError("replay observations differ")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--source", default=check.UPSTREAM)
    p.add_argument("--cpi-evidence", required=True, type=Path)
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    metadata_result = subprocess.run(
        [
            "cargo",
            "+1.97.1",
            "metadata",
            "--locked",
            "--format-version",
            "1",
            "--manifest-path",
            "runner-v3/Cargo.toml",
        ],
        cwd=check.ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    (out / "cargo-metadata.stderr.log").write_text(metadata_result.stderr)
    metadata = json.loads(metadata_result.stdout)
    package = next(
        p
        for p in metadata["packages"]
        if p["name"] == "litesvm" and p["version"] == "0.18.2"
    )
    crate = Path(package["manifest_path"]).parent
    locked = tomllib.loads((check.ROOT / "runner-v3/Cargo.lock").read_text())
    package_checksum = next(
        p["checksum"]
        for p in locked["package"]
        if p["name"] == "litesvm" and p["version"] == "0.18.2"
    )
    archive = crate.parents[2] / "cache" / crate.parent.name / "litesvm-0.18.2.crate"
    if check.digest(archive) != package_checksum:
        raise RuntimeError("published crate archive differs from Cargo.lock")
    program_names = ("spl_token-3.5.0.so", "pinocchio_token_program.so")
    provenance = {}
    with tarfile.open(archive, "r:gz") as package_archive:
        for name in program_names:
            relative = "src/programs/elf/" + name
            member = package_archive.extractfile("litesvm-0.18.2/" + relative)
            if member is None or member.read() != (crate / relative).read_bytes():
                raise RuntimeError(
                    "vendored binary differs from the locked crate archive"
                )
            provenance[name] = dict(
                sha256=check.digest(crate / relative), crate_path=relative
            )
    check.json_write(
        out / "token-binary-provenance.json",
        dict(
            crate="litesvm",
            version="0.18.2",
            crate_checksum=package_checksum,
            binaries=provenance,
            source="https://crates.io/crates/litesvm/0.18.2",
            scope="Exact published crate artifacts; their source-to-binary reproducibility is not established here.",
        ),
    )
    baseline = crate / "src/programs/elf" / program_names[0]
    candidate = crate / "src/programs/elf" / program_names[1]
    token = execute(
        check.ROOT / "examples/token-upgrade/manifest.json",
        baseline,
        candidate,
        out / "token",
        0,
    )
    replay(out / "token", out / "token-replay", "token/transfer", 0)
    wrong = token_manifest()
    wrong["fixtures"] = wrong["fixtures"][:1]
    wrong["fixtures"][0]["expected"]["accounts"][1]["data"][64] += 1
    check.json_write(out / "wrong-input.json", wrong)
    negative = execute(
        out / "wrong-input.json", baseline, candidate, out / "wrong-expectation", 1
    )
    if negative["failed"] != 1 or set(negative["results"][0]["reasons"]) != {
        "baseline_vs_expected",
        "candidate_vs_expected",
    }:
        raise RuntimeError("upgrade wrong expectation did not fail both binaries")
    budget = token_manifest()
    budget["fixtures"] = budget["fixtures"][:1]
    budget["fixtures"][0]["max_compute_units"] = 1
    check.json_write(out / "budget-input.json", budget)
    budget_result = execute(
        out / "budget-input.json", baseline, candidate, out / "compute-budget", 1
    )
    if budget_result["results"][0]["reasons"] != ["compute_limit_exceeded"]:
        raise RuntimeError("CU budget failure not isolated")
    # Build a deliberately changed callee: the source is saved and never used as a production fixture.
    check.WORK = check.ROOT / ".work/upgrade-fixture"
    check.prepare(args.source, out, check.SBPF_V3_REVISION)
    original = (check.ROOT / "examples/cpi/Callee.lean").read_text()
    old = "checkedAdd64 count amount"
    if original.count(old) != 1:
        raise RuntimeError("regression source location changed")
    regression = original.replace(old, "checkedAdd64 count (amount + 1)")
    (out / "CalleeRegression.lean").write_text(regression)
    (check.WORK / "CalleeRegression.lean").write_text(regression)
    with (check.WORK / "lakefile.toml").open("a") as f:
        f.write('\n[[lean_lib]]\nname = "CalleeRegression"\n')
    check.invoke(
        ["lake", "build", "LeanSVM", "lean-svm", "CalleeRegression"],
        check.WORK,
        out / "regression-build.log",
    )
    candidate = out / "regression.so"
    check.invoke(
        check.compile_command(
            "CalleeRegression",
            "Callee.entrypoint",
            candidate,
            check.SBPF_V3_REVISION,
            True,
        ),
        check.WORK,
        out / "regression-compile.log",
    )
    cpi = args.cpi_evidence.resolve()
    cpi_report = json.loads((cpi / "report.json").read_text())
    for name in ("Callee.so", "Callee.lean"):
        if check.digest(cpi / name) != cpi_report["artifact_sha256"][name]:
            raise RuntimeError("CPI callee checksum differs")
    if (cpi / "Callee.lean").read_text() != original:
        raise RuntimeError("CPI baseline source changed")
    before = [account(2, 10), account(1, 40, writable=False)]
    after = deepcopy(before)
    after[0]["data"][32:40] = u64(15)
    value = dict(
        format=upgrade.FORMAT,
        program_id=[10] * 32,
        dependencies=[],
        fixtures=[
            dict(
                id="upgrade/callee-add",
                accounts=before,
                program_accounts=[],
                data=[0] + u64(5),
                max_compute_increase=100,
                expected=dict(
                    code=0, runtime_error=None, accounts=after, return_data=None
                ),
            )
        ],
    )
    check.json_write(out / "regression-input.json", value)
    bad = execute(
        out / "regression-input.json",
        cpi / "Callee.so",
        candidate,
        out / "behavior-regression",
        1,
    )
    if (
        bad["results"][0]["reasons"] != ["candidate_vs_expected"]
        or bad["results"][0]["differences"]["candidate_vs_expected"][0]["path"]
        != "accounts[0].data[32]"
    ):
        raise RuntimeError("compiled behavior regression not isolated")
    replay(out / "behavior-regression", out / "failure-replay", "upgrade/callee-add", 1)
    # Give the reducer irrelevant state bytes and an unused account to remove.
    # The deliberate extra-increment defect and its expectation stay unchanged.
    padded = deepcopy(value)
    f = padded["fixtures"][0]
    f["accounts"][0]["data"] += [85] * 128
    f["expected"]["accounts"][0]["data"] += [85] * 128
    extra = account(3, 99, signer=False, writable=False)
    f["accounts"].append(deepcopy(extra))
    f["expected"]["accounts"].append(deepcopy(extra))
    check.json_write(out / "padded-regression-input.json", padded)
    execute(
        out / "padded-regression-input.json",
        cpi / "Callee.so",
        candidate,
        out / "padded-regression",
        1,
    )
    from scripts.check_reduction import validate_reduction

    reduction = validate_reduction(
        out / "padded-regression", out / "reduction", "upgrade/callee-add"
    )
    from scripts.check_capture import validate_capture, validate_dependency_capture

    captured = validate_capture(out / "padded-regression", out / "capture")
    captured_dependency = validate_dependency_capture(cpi, out / "capture-dependency")
    result = dict(
        format="lean-svm-check/upgrade-suite-v1",
        status="passed",
        token_cases=token["passed"],
        wrong_expectation_detected=True,
        compute_budget_detected=True,
        compiled_regression_detected=True,
        successful_replay=True,
        failure_replay=True,
        failure_reduction=reduction,
        state_capture=captured,
        dependency_capture=captured_dependency,
        independent_developer_pilot="pending",
        reports={
            n: check.digest(out / n / "report.json")
            for n in (
                "token",
                "token-replay",
                "wrong-expectation",
                "compute-budget",
                "behavior-regression",
                "failure-replay",
            )
        },
    )
    check.json_write(out / "report.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
