"""Reject ambiguous upgrades, hidden state changes, and misleading recorded verdicts."""

from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest
import check
import upgrade
import cpi
from scripts import token_upgrade_fixtures, cpi_fixtures


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.manifest = token_upgrade_fixtures.manifest()
        self.manifest["fixtures"] = self.manifest["fixtures"][:1]
        self.fixture = self.manifest["fixtures"][0]
        self.baseline = [
            deepcopy(self.fixture["expected"])
            | dict(id=self.fixture["id"], compute_units=100, logs=[])
        ]

    def test_state_difference_has_exact_byte_path(self):
        candidate = deepcopy(self.baseline)
        candidate[0]["accounts"][1]["data"][64] += 1
        row = upgrade.compare(self.manifest, self.baseline, candidate)[0]
        self.assertFalse(row["passed"])
        self.assertEqual(
            row["differences"]["candidate_vs_expected"][0]["path"],
            "accounts[1].data[64]",
        )

    def test_both_binaries_agreeing_with_wrong_expectation_still_fail(self):
        self.fixture["expected"]["accounts"][1]["data"][64] += 1
        row = upgrade.compare(self.manifest, self.baseline, deepcopy(self.baseline))[0]
        self.assertEqual(
            set(row["reasons"]), {"baseline_vs_expected", "candidate_vs_expected"}
        )
        self.assertEqual(row["baseline_vs_candidate"], [])

    def test_compute_budget_checks_absolute_limit_and_increase(self):
        candidate = deepcopy(self.baseline)
        candidate[0]["compute_units"] = 101
        self.assertEqual(
            upgrade.compare(self.manifest, self.baseline, candidate)[0]["reasons"],
            ["compute_increase_budget_exceeded"],
        )
        self.fixture["max_compute_increase"] = 1
        self.assertTrue(
            upgrade.compare(self.manifest, self.baseline, candidate)[0]["passed"]
        )
        self.fixture["max_compute_units"] = 100
        self.assertEqual(
            upgrade.compare(self.manifest, self.baseline, candidate)[0]["reasons"],
            ["compute_limit_exceeded"],
        )

    def test_explicit_candidate_expectation_does_not_relax_baseline(self):
        candidate = deepcopy(self.baseline)
        candidate[0]["accounts"][1]["data"][64] += 1
        self.fixture["candidate_expected"] = upgrade.project(candidate[0])
        row = upgrade.compare(self.manifest, self.baseline, candidate)[0]
        self.assertTrue(row["passed"])
        self.assertTrue(row["intentional_behavior_change"])
        self.fixture["expected"]["accounts"][1]["data"][64] += 5
        self.assertIn(
            "baseline_vs_expected",
            upgrade.compare(self.manifest, self.baseline, candidate)[0]["reasons"],
        )

    def test_raw_errors_cannot_hide_behind_null_codes(self):
        fixture = deepcopy(self.fixture)
        fixture["expected"].update(
            code=None,
            runtime_error="InstructionError(0, PrivilegeEscalation)",
            accounts=deepcopy(fixture["accounts"]),
        )
        a = deepcopy(fixture["expected"]) | dict(
            id=fixture["id"], compute_units=100, logs=[]
        )
        b = deepcopy(a)
        b["runtime_error"] = "InstructionError(0, ProgramFailedToComplete)"
        row = upgrade.compare(self.manifest | {"fixtures": [fixture]}, [a], [b])[0]
        self.assertFalse(row["passed"])
        self.assertEqual(
            row["differences"]["candidate_vs_expected"][0]["path"], "runtime_error"
        )

    def test_aliases_unknown_programs_and_boolean_budgets_rejected(self):
        for mutation in ("alias", "program", "budget"):
            value = deepcopy(self.manifest)
            f = value["fixtures"][0]
            if mutation == "alias":
                f["accounts"][1]["address"] = f["accounts"][0]["address"]
            if mutation == "program":
                f["program_accounts"] = [[11] * 32]
            if mutation == "budget":
                f["max_compute_increase"] = True
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                upgrade.validate_manifest(value)

    def test_report_verdict_and_execution_input_tampering_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            check.json_write(path / "manifest.json", self.manifest)
            inputs = [
                {
                    k: self.fixture[k]
                    for k in ("id", "data", "accounts", "program_accounts")
                }
                | {"program_id": self.manifest["program_id"]}
            ]
            for name, rows in [
                ("fixtures", inputs),
                ("baseline", self.baseline),
                ("candidate", self.baseline),
            ]:
                (path / f"{name}.jsonl").write_text(
                    "".join(json.dumps(r) + "\n" for r in rows)
                )
            (path / "baseline.so").write_bytes(b"test")
            (path / "candidate.so").write_bytes(b"test")
            names = [
                "manifest.json",
                "fixtures.jsonl",
                "baseline.jsonl",
                "candidate.jsonl",
                "baseline.so",
                "candidate.so",
            ]
            report = dict(
                format=upgrade.FORMAT,
                runtime=check.runtime_config(check.SBPF_V3_REVISION)["runtime"],
                artifact_sha256={n: check.digest(path / n) for n in names},
                fixture_count=1,
                passed=1,
                failed=0,
                status="passed",
                results=upgrade.compare(self.manifest, self.baseline, self.baseline),
            )
            check.json_write(path / "report.json", report)
            upgrade.verify_evidence(path)
            report["results"][0]["passed"] = False
            check.json_write(path / "report.json", report)
            with self.assertRaisesRegex(ValueError, "verdict"):
                upgrade.verify_evidence(path)
            report["results"][0]["passed"] = True
            inputs[0]["data"][1] = 6
            (path / "fixtures.jsonl").write_text(json.dumps(inputs[0]) + "\n")
            report["artifact_sha256"]["fixtures.jsonl"] = check.digest(
                path / "fixtures.jsonl"
            )
            check.json_write(path / "report.json", report)
            with self.assertRaisesRegex(ValueError, "inputs differ"):
                upgrade.verify_evidence(path)

    def test_cpi_manifest_rejects_aliases_and_failure_partial_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "manifest.json"
            check.json_write(p, cpi_fixtures.manifest())
            cpi.load_manifest(p)
            value = cpi_fixtures.manifest()
            value["fixtures"][0]["accounts"][1]["address"] = value["fixtures"][0][
                "accounts"
            ][0]["address"]
            check.json_write(p, value)
            with self.assertRaisesRegex(ValueError, "aliased"):
                cpi.load_manifest(p)
            value = cpi_fixtures.manifest()
            value["fixtures"][0]["expected"]["code"] = 2 << 32
            check.json_write(p, value)
            with self.assertRaisesRegex(ValueError, "roll back"):
                cpi.load_manifest(p)

    def test_v3_command_uses_new_cli_and_checks_actual_elf_header(self):
        cmd = check.compile_command(
            "M", "M.entrypoint", "out.so", check.SBPF_V3_REVISION
        )
        self.assertNotIn("--sbpf", cmd)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "program.so"
            data = bytearray(64)
            data[:6] = b"\x7fELF\x02\x01"
            p.write_bytes(data)
            with self.assertRaises(ValueError):
                check.verify_elf_target(p, check.SBPF_V3_REVISION)
            data[48] = 3
            p.write_bytes(data)
            check.verify_elf_target(p, check.SBPF_V3_REVISION)
            with self.assertRaises(ValueError):
                check.verify_elf_target(p, check.NATIVE_MEMCMP_REVISION)


if __name__ == "__main__":
    unittest.main()
