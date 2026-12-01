#!/usr/bin/env python3
"""Reproduce the pinned sBPF v3, CPI, and program-upgrade evaluation."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
from scripts.check_current_upstream import SUITES
from scripts.check_error_propagation import read_execution


def execute(arguments, expected=0):
    print("+ " + " ".join(map(str, arguments)), flush=True)
    result = subprocess.run(
        [sys.executable, *map(str, arguments)],
        cwd=check.ROOT,
        check=False,
        timeout=2400,
    )
    if result.returncode != expected:
        raise RuntimeError(f"expected exit {expected}, got {result.returncode}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source", default=check.UPSTREAM)
    parser.add_argument("--runtime-source", type=Path, help="Pinned independent v3 runtime checkout")
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists():
        raise ValueError("output must not exist")
    lean = check.capture(["lean", "--version"], check.ROOT)
    rust = check.capture(["rustc", "+1.97.1", "--version"], check.ROOT)
    if "version 4.36.0," not in lean or not rust.startswith("rustc 1.97.1 "):
        raise RuntimeError("expected Lean 4.36.0 and Rust 1.97.1")
    out.mkdir(parents=True)
    revision = check.SBPF_V3_REVISION
    execute(
        [
            "check.py",
            "run",
            "--mode",
            "baseline",
            "--revision",
            revision,
            "--source",
            args.source,
            "--output",
            out / "corpus",
            "--upstream-examples",
        ]
    )
    core = json.loads((out / "corpus/report.json").read_text())
    if (
        core["status"] != "passed"
        or core["fixture_count"] != 771
        or core["target"] != "sbpf-v3"
        or core["upstream_examples"]["runtime_test_groups"] != 10
    ):
        raise RuntimeError("incomplete v3 corpus or upstream runtime groups")
    for name, count in SUITES.items():
        execute(
            [
                "external.py",
                "--manifest",
                f"examples/{name}/manifest.json",
                "--revision",
                revision,
                "--source",
                args.source,
                "--output",
                out / "external" / name,
            ]
        )
        report, _ = read_execution(out / "external" / name, revision, count)
        if (
            report["failed"]
            or report["target"] != "sbpf-v3"
            or report["model_correction"] != "upstream_native"
        ):
            raise RuntimeError("external suite mismatch")
    execute(
        [
            "scripts/check_sha256.py",
            "--revision",
            revision,
            "--source",
            args.source,
            "--output",
            out / "sha256",
        ]
    )
    execute(
        [
            "scripts/check_accounts.py",
            "--revision",
            revision,
            "--source",
            args.source,
            "--output",
            out / "accounts",
        ]
    )
    if args.runtime_source:
        execute(["scripts/check_runtime_matrix.py", "--accounts-suite", out / "accounts",
                 "--runtime-source", args.runtime_source.resolve(), "--output", out / "runtime-matrix"])
    execute(["scripts/check_cpi.py", "--source", args.source, "--output", out / "cpi"])
    execute(
        [
            "scripts/check_upgrade.py",
            "--source",
            args.source,
            "--cpi-evidence",
            out / "cpi/positive",
            "--output",
            out / "upgrade",
        ]
    )
    reports = {
        str(p.relative_to(out)): check.digest(p) for p in out.rglob("report.json")
    }
    result = dict(
        format="lean-svm-check/v3-evaluation-v1",
        status="passed",
        created_at=datetime.now(timezone.utc).isoformat(),
        upstream_revision=revision,
        target="sbpf-v3",
        runtime=check.runtime_config(revision)["runtime"],
        versions={"lean": lean, "rust": rust},
        positive_cases={
            "corpus": 771,
            "external": sum(SUITES.values()),
            "sha256": 154,
            "accounts": 41,
            "cpi": 23,
            "token_upgrade": 6,
        },
        upstream_runtime_groups=10,
        controls={
            "sha256_wrong_digest": "detected",
            "account_wrong_expectation": "detected",
            "account_raw_faults": 2,
            "cpi_wrong_expectation": "detected",
            "cpi_privilege_faults": 2,
            "upgrade_wrong_expectation": "detected",
            "upgrade_compute_budget": "detected",
            "upgrade_compiled_regression": "detected",
            "successful_and_failed_replay": "reproduced",
        },
        reports=reports,
        limits={
            "v3_independent_third_runtime": "41 bounded account cases and 3 controls" if args.runtime_source else "not requested",
            "native_cpi_privilege_fault_result": "typed native faults compared for the bounded pair",
            "independent_developer_pilot": "pending",
            "historical_mainnet_replay": "not implemented",
            "general_compiler_correctness": "not established",
        },
    )
    check.json_write(out / "report.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
