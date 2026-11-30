#!/usr/bin/env python3
"""Require bounded CPI agreement, reject a wrong expectation, and expose raw privilege faults."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import accounts, check, cpi
from scripts.cpi_fixtures import manifest, controls


def execute(path, output, source, expected_exit):
    r = subprocess.run(
        [
            sys.executable,
            str(check.ROOT / "cpi.py"),
            "--manifest",
            str(path),
            "--output",
            str(output),
            "--source",
            source,
        ],
        cwd=check.ROOT,
        timeout=1800,
        check=False,
    )
    if r.returncode != expected_exit:
        raise RuntimeError(f"CPI: expected exit {expected_exit}, got {r.returncode}")
    report = json.loads((output / "report.json").read_text())
    value = cpi.load_manifest(output / "manifest.json")
    for name, digest in report["artifact_sha256"].items():
        if check.digest(output / name) != digest:
            raise RuntimeError("CPI evidence checksum mismatch")
    observed = [
        [json.loads(l) for l in (output / f"{name}.jsonl").read_text().splitlines()]
        for name in ("model", "runtime")
    ]
    if accounts.compare(value["fixtures"], *observed) != report["results"]:
        raise RuntimeError("CPI verdict mismatch")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--source", default=check.UPSTREAM)
    a = p.parse_args()
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    positive = execute(
        check.ROOT / "examples/cpi/manifest.json", out / "positive", a.source, 0
    )
    if positive["passed"] != len(manifest()["fixtures"]) or positive["failed"]:
        raise RuntimeError("incomplete CPI positives")
    reports = []
    for name, value in zip(("wrong-expectation", "privilege-faults"), controls()):
        path = out / (name + "-input.json")
        check.json_write(path, value)
        reports.append(execute(path, out / name, a.source, 1))
    wrong, faults = reports
    if wrong["failed"] != 1 or set(wrong["results"][0]["reasons"]) != {
        "model_vs_expected",
        "runtime_vs_expected",
    }:
        raise RuntimeError("wrong CPI expectation was not isolated")
    if faults["fixture_count"] != 2 or faults["failed"] != 2:
        raise RuntimeError("missing privilege controls")
    for fixture, row in zip(controls()[1]["fixtures"], faults["results"]):
        if (
            row["runtime"]["code"] is not None
            or row["runtime"]["runtime_error"]
            != "InstructionError(0, PrivilegeEscalation)"
            or row["runtime"]["accounts"] != fixture["accounts"]
            or row["model"]["accounts"] != fixture["accounts"]
            or row["model"]["model_limitations"]
            != ["cpi_privilege_fault_not_representable_as_program_code"]
        ):
            raise RuntimeError(
                "CPI privilege fault must roll back with a visible native result-type gap"
            )
    result = dict(
        format="lean-svm-check/cpi-suite-v1",
        status="passed",
        positive_cases=positive["passed"],
        wrong_expectation_detected=True,
        privilege_faults_detected=2,
        native_privilege_fault_equivalence="not established",
        reports={
            name: check.digest(out / name / "report.json")
            for name in ("positive", "wrong-expectation", "privilege-faults")
        },
    )
    check.json_write(out / "report.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
