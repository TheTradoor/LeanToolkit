import copy
import json
from pathlib import Path
import tempfile
import unittest

from fixtures import compare, memcmp_case, oracle
from portable import (CONTRACT, canonical, export_report, load_portable, sha,
                      strict_loads, validate_payload)


def sample():
    fixture = memcmp_case("memcmp/one", [1], [2], 1)
    result = oracle(fixture)
    runtime = {**result, "compute_units": 44, "runtime_error": None,
               "owner_unchanged": True, "executable_unchanged": True}
    rows = compare([fixture], [result], [runtime])
    raw = json.dumps(fixture, separators=(",", ":")) + "\n"
    report = dict(schema_version=1, upstream_revision="a" * 40, target="sbpf-v0", runtime="test runtime",
                  strict_proof_dependencies=False, source_sha256={"fixtures.py": "b" * 64},
                  runner_sha256="c" * 64, versions=dict(lean="test", rust="test", cargo="test", python="test"),
                  fixture_sha256=sha(raw), fixture_count=1, baseline_counterexample_reproduced=False,
                  status="passed", runs=[dict(mode="fixed", total=1, passed=1, failed=0, failures=[],
                  proofs=[], artifact_sha256={"memcmp.so": "d" * 64}, runtime_model_sha256="e" * 64)])
    return dict(contract=CONTRACT, report=report, fixtures_jsonl=raw, runs=[dict(mode="fixed", results=rows)])


class PortableTests(unittest.TestCase):
    def setUp(self):
        self.payload = sample()

    def test_fixed_only_report_and_round_trip(self):
        validate_payload(self.payload)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "fixed").mkdir()
            (path / "report.json").write_text(json.dumps(self.payload["report"]))
            (path / "fixtures.jsonl").write_text(self.payload["fixtures_jsonl"])
            (path / "fixed/results.json").write_text(json.dumps(self.payload["runs"][0]["results"]))
            destination = export_report(path, path / "portable.json")
            self.assertEqual(load_portable(destination), self.payload)
            with self.assertRaises(ValueError):
                export_report(path, destination)

    def test_tampered_reference_and_verdict_rejected(self):
        row = self.payload["runs"][0]["results"][0]
        row["model"]["data"] = [0] * 16
        row["runtime"]["data"] = [0] * 16
        row["expected"]["data"] = [0] * 16
        with self.assertRaisesRegex(ValueError, "reference"):
            validate_payload(self.payload)

    def test_missing_duplicate_and_reordered_results_rejected(self):
        self.payload["runs"][0]["results"] *= 2
        with self.assertRaises(ValueError):
            validate_payload(self.payload)

    def test_fixture_hash_mismatch_rejected(self):
        self.payload["fixtures_jsonl"] += "\n"
        with self.assertRaisesRegex(ValueError, "hash"):
            validate_payload(self.payload)

    def test_unsafe_numbers_and_nonfinite_json_rejected(self):
        self.payload["report"]["seed"] = 2 ** 53
        with self.assertRaisesRegex(ValueError, "range"):
            validate_payload(self.payload)
        for text in ('{"x":NaN}', '{"x":1,"x":2}'):
            with self.assertRaises(ValueError):
                strict_loads(text)

    def test_summary_and_overall_status_rejected(self):
        p = copy.deepcopy(self.payload); p["report"]["runs"][0]["passed"] = 0
        with self.assertRaises(ValueError): validate_payload(p)
        p = copy.deepcopy(self.payload); p["report"]["status"] = "failed"
        with self.assertRaises(ValueError): validate_payload(p)

    def test_booleans_cannot_replace_numeric_metadata(self):
        for field in ("schema_version", "fixture_count"):
            p = copy.deepcopy(self.payload); p["report"][field] = True
            with self.assertRaises(ValueError): validate_payload(p)
        for field, value in (("total", True), ("passed", True), ("failed", False)):
            p = copy.deepcopy(self.payload); p["report"]["runs"][0][field] = value
            with self.assertRaises(ValueError): validate_payload(p)

    def test_error_state_rollback_is_validated(self):
        fixture = json.loads(self.payload["fixtures_jsonl"]); fixture["writable"] = False
        self.payload["fixtures_jsonl"] = json.dumps(fixture) + "\n"
        self.payload["report"]["fixture_sha256"] = sha(self.payload["fixtures_jsonl"])
        result = oracle(fixture)
        runtime = {**result, "compute_units": 20, "runtime_error": "readonly", "owner_unchanged": True, "executable_unchanged": True}
        self.payload["runs"][0]["results"] = compare([fixture], [result], [runtime])
        validate_payload(self.payload)
        self.payload["runs"][0]["results"][0]["runtime"]["data"] = [0] * 16
        with self.assertRaises(ValueError): validate_payload(self.payload)

    def test_unknown_error_code_can_be_recorded_as_failure(self):
        row = self.payload["runs"][0]["results"][0]; row["runtime"]["code"] = None
        row["runtime"]["runtime_error"] = "unmapped runtime error"
        f = json.loads(self.payload["fixtures_jsonl"])
        row = compare([f], [row["model"]], [row["runtime"]])[0]
        self.payload["runs"][0]["results"] = [row]
        summary = self.payload["report"]["runs"][0]
        summary.update(passed=0, failed=1, failures=[dict(id=row["id"], reasons=row["reasons"])])
        self.payload["report"]["status"] = "failed"
        validate_payload(self.payload)

    def test_untrusted_mode_cannot_select_arbitrary_result_path(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp); (p / "report.json").write_text('{"runs":[{"mode":"../../outside"}]}')
            with self.assertRaisesRegex(ValueError, "no result files"):
                export_report(p, p / "out.json")

    def test_payload_checksum_and_canonical_encoding(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "report.json"; raw = canonical(self.payload)
            envelope = dict(format="lean-svm-check/portable", version=1, payload_json=raw, payload_sha256=sha(raw))
            p.write_text(json.dumps(envelope)); self.assertEqual(load_portable(p), self.payload)
            envelope["payload_sha256"] = "0" * 64; p.write_text(json.dumps(envelope))
            with self.assertRaisesRegex(ValueError, "checksum"):
                load_portable(p)


if __name__ == "__main__":
    unittest.main()
