#!/usr/bin/env python3
"""Execute reduction, standalone replay, no-progress and tamper controls."""

import argparse
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check
import minimize
import upgrade


def command(args, expected=0):
    result = subprocess.run([sys.executable, str(check.ROOT / "upgrade.py"), *map(str, args)],
                            cwd=check.ROOT, check=False, timeout=1800)
    if result.returncode != expected:
        raise RuntimeError(f"reduction command expected {expected}, got {result.returncode}")


def validate_reduction(source, output, case):
    source, output = Path(source).resolve(), Path(output).resolve()
    command(["minimize", "--input", source, "--case", case, "--output", output])
    report = minimize.verify_reduction(output)
    if not report["reduced"] or report["after"]["accounts"] != 2 or report["after"]["account_bytes"] != 40:
        raise RuntimeError("unused state/account reduction was not demonstrated")
    command(["verify-reduction", "--input", output])
    # Re-execute with only the final evidence directory, no original paths.
    with tempfile.TemporaryDirectory() as tmp:
        isolated = Path(tmp) / "saved"
        shutil.copytree(output / "replay", isolated)
        command(["replay", "--input", isolated, "--case", case,
                 "--output", output / "isolated-replay"], 1)
    final = upgrade.verify_evidence(output / "replay")[0]
    isolated_report = upgrade.verify_evidence(output / "isolated-replay")[0]
    if final["results"] != isolated_report["results"]:
        raise RuntimeError("isolated reduction replay differs")
    # A single rejected attempt must report no reduction honestly.
    command(["minimize", "--input", output / "replay", "--case", case,
             "--output", output / "budget-control", "--max-trials", "1"])
    budget = minimize.verify_reduction(output / "budget-control")
    if budget["reduced"] or budget["stop_reason"] != "trial_budget":
        raise RuntimeError("bounded no-progress control was misreported")
    tamper = deepcopy(report)
    tamper["after"]["account_bytes"] += 1
    check.json_write(output / "reduction.json", tamper)
    try:
        command(["verify-reduction", "--input", output], 2)
    finally:
        check.json_write(output / "reduction.json", report)
    minimize.verify_reduction(output)
    result = dict(status="passed", before=report["before"], after=report["after"],
                  trials=len(report["attempts"]), stop_reason=report["stop_reason"],
                  unchanged_failure=True, independent_replay=True, isolated_replay=True,
                  no_progress_control=True, tampered_summary_rejected=True,
                  reduction_report_sha256=check.digest(output / "reduction.json"))
    check.json_write(output / "validation.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--case", default="upgrade/callee-add")
    a = p.parse_args()
    validate_reduction(a.input, a.output, a.case)
