"""CI assertion for a known failing upstream revision, not a passing execution run."""
import json
from pathlib import Path
import sys

directory = Path(sys.argv[1])
report = json.loads((directory / "report.json").read_text())
assert report["upstream_revision"] == "3362ad7e9ee77a16002aa3b4e32886e3081de2e4"
assert report["status"] == "failed"
baseline, fixed = report["runs"]
assert baseline["mode"] == "baseline" and baseline["failed"] == 204
assert fixed["mode"] == "fixed" and fixed["passed"] == 765 and fixed["failed"] == 6
assert {f["id"] for f in fixed["failures"]} == {f"arithmetic/wide/2/{n}" for n in (23, 24, 25, 51, 52, 53)}
assert all(f["reasons"] == ["runtime_vs_reference", "model_vs_runtime"] for f in fixed["failures"])
assert fixed["compilation_probe"]["status"] == "compiled_not_executed"
assert report["upstream_examples"]["status"] == "passed"
assert report["upstream_examples"]["examples"] == 8
print("Reproduced all six known candidate regressions; candidate execution status remains FAILED.")
