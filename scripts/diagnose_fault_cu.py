#!/usr/bin/env python3
"""Reproduce pinned v3 account-fault CU accounting; run an isolated counterfactual."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check
import runtime_matrix as matrix

ARCHIVE = "web/dist/downloads/LeanToolkit_Runtime_Matrix_v3_2026-12-01.zip"
PREFIX = "runtime-matrix-v3/runtime-faults/account-evidence/"
MARKER = "          -- (a fault in the program's own instructions costs it all it had left)\n          units := budget"


def invoke(args, cwd=ROOT):
    return subprocess.run(list(map(str, args)), cwd=cwd, text=True, capture_output=True,
                          check=True, timeout=1200).stdout


def build(source, out, adapter, compiler=None):
    out.mkdir(parents=True)
    (out / "MatrixMain.lean").write_text(adapter)
    if compiler is None:
        compiler = out / "leanc-from-source"
        invoke(["cc", "-std=gnu11", "-O2", "-ffreestanding", "-fno-stack-protector",
                "-fno-builtin", "-nostdlib", "-static", "-o", compiler,
                *sorted((source / "leanc").glob("*.c"))])
    binary = out / "matrix"
    invoke([compiler, "-I", source / "rt", "-I", source / "lib", "-I", source / "client",
            "-o", binary, out / "MatrixMain.lean"], source)
    return compiler, binary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    source, out = args.runtime_source.resolve(), args.output.resolve()
    if out.is_relative_to(source):
        raise ValueError("output must be outside the runtime source")
    lock = matrix.verify_source(source, "sbpf-v3")
    if out.exists():
        raise ValueError("output must not exist")
    expected = next(line.split()[0] for line in (ROOT / "SHA256SUMS").read_text().splitlines()
                    if line.split()[-1].lstrip("*") == ARCHIVE)
    if check.digest(ROOT / ARCHIVE) != expected:
        raise ValueError("recorded archive checksum mismatch")
    out.mkdir(parents=True)
    original = out / "recorded-inputs"
    original.mkdir()
    with zipfile.ZipFile(ROOT / ARCHIVE) as archive:
        for name in matrix.EVIDENCE_FILES:
            (original / name).write_bytes(archive.read(PREFIX + name))
    manifest, _, recorded = matrix.load_evidence(original)
    binary = original / "program.so"
    fixtures = [{k: deepcopy(f[k]) for k in ("id", "data", "accounts")}
                for f in manifest["fixtures"]]
    # Reduce account data to the authority + u64 value actually accessed.
    for f in fixtures:
        f["accounts"][0]["data"] = f["accounts"][0]["data"][:40]
    control = deepcopy(fixtures[0])
    control["id"] = "control/authorized-raw-write"
    control["accounts"][0]["writable"] = True
    fixtures.append(control)
    inputs = out / "fixtures.jsonl"
    inputs.write_text("".join(json.dumps(f) + "\n" for f in fixtures))
    invoke(["cargo", "+1.97.1", "build", "--locked", "--release", "--manifest-path",
            ROOT / "runner-v3/Cargo.toml", "--bin", "account-runner", "--bin", "feature-profile"])
    reference_binary = ROOT / "runner-v3/target/release/account-runner"
    features = json.loads(invoke([ROOT / "runner-v3/target/release/feature-profile"]))
    if features["virtual_address_space_adjustments"] or features["account_data_direct_mapping"]:
        raise RuntimeError("reference feature profile changed")
    reference = [json.loads(x) for x in invoke([reference_binary, binary, inputs]).splitlines()]
    if [r.get("id") for r in reference] != [f["id"] for f in fixtures]:
        raise RuntimeError("reference returned missing, extra or reordered cases")
    adapter = matrix.ADAPTER_V3.read_text()
    compiler, independent = build(source, out / "original", adapter)
    # Change only the v0/v3 refused-access charging line in a disposable source copy.
    experiment = out / "experimental-source"
    for directory in ("leanc", "rt", "lib", "client"):
        shutil.copytree(source / directory, experiment / directory)
    path = experiment / "lib/Solana/Sbpf.lean"
    before = path.read_text()
    if before.count(MARKER) != 2:
        raise ValueError("pinned fault branch no longer matches")
    path.write_text(MARKER.replace("units := budget", "units := units").join(before.rsplit(MARKER, 1)))
    _, counterfactual = build(experiment, out / "counterfactual", adapter, compiler)
    _, low_budget = build(source, out / "budget-5000", adapter.replace(
        "200000).add programId", "5000).add programId"), compiler)
    results = []
    for f, ref in zip(fixtures, reference):
        observations = {name: json.loads(invoke(matrix.command(runner, binary, f)))
                        for name, runner in (("pinned", independent),
                            ("counterfactual", counterfactual), ("budget_5000", low_budget))}
        pinned, changed, low = (observations[k] for k in ("pinned", "counterfactual", "budget_5000"))
        if {k: v for k, v in pinned.items() if k != "compute_units"} != {
                k: v for k, v in changed.items() if k != "compute_units"}:
            raise RuntimeError("counterfactual changed non-CU behavior")
        if {k: v for k, v in pinned.items() if k != "compute_units"} != {
                k: v for k, v in low.items() if k != "compute_units"}:
            raise RuntimeError("budget change altered non-CU behavior")
        if changed["accounts"] != ref["accounts"]:
            raise RuntimeError("counterfactual changed reference account outcome")
        fault = f["id"].startswith("fault/")
        if fault:
            if (ref["code"] is not None or not ref["runtime_error"] or pinned["code"] is not None
                    or ref["accounts"] != f["accounts"] or pinned["accounts"] != f["accounts"]
                    or ref["compute_units"] != 26 or pinned["compute_units"] != 200000
                    or changed["compute_units"] != 24 or low["compute_units"] != 5000):
                raise RuntimeError("fault reproduction drift")
        elif (ref["code"] != 0 or pinned["code"] != 0 or pinned != changed or pinned != low
              or ref["compute_units"] != 26 or pinned["compute_units"] != 26):
            raise RuntimeError("authorized-write control failed")
        results.append(dict(id=f["id"], reference=ref, **observations))
    report = dict(format="leantoolkit/fault-cu-diagnosis-v1", status="passed",
        runtime_revision=lock["revision"] if "revision" in lock else lock,
        reference_features=features, harness_sha256={name:check.digest(ROOT/name) for name in ("scripts/diagnose_fault_cu.py", "runner-v3/Cargo.lock", "runner/src/bin/account-runner.rs", "runner-v3/src/bin/feature-profile.rs")},
        archive_sha256=expected, program_sha256=check.digest(binary),
        adapter_sha256=check.digest(matrix.ADAPTER_V3),
        reference_binary_sha256=check.digest(reference_binary),
        original_source_sha256=check.digest(source / "lib/Solana/Sbpf.lean"),
        counterfactual_source_sha256=check.digest(path),
        results=results,
        scope="Fresh VM execution of a recorded compiled v3 ELF, one account, 40 data bytes. "
              "Counterfactual changes one v3 charging assignment only; not an upstream fix or general equivalence proof.")
    check.json_write(out / "report.json", report)
    print(json.dumps({"status": "passed", "cases": len(results), "report": str(out / "report.json")}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        print(f"fault CU diagnosis failed: {e}", file=sys.stderr)
        raise SystemExit(2)
