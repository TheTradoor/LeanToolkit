"""Keep reduction failures honest: preserve the contract, reject unrelated errors."""

from copy import deepcopy
from unittest import mock
import unittest

import minimize
import upgrade
from scripts import token_upgrade_fixtures


class ReductionTests(unittest.TestCase):
    def setUp(self):
        self.manifest = token_upgrade_fixtures.manifest()
        self.manifest["fixtures"] = self.manifest["fixtures"][:1]
        self.fixture = self.manifest["fixtures"][0]

    def result(self, fixture, *, wrong_byte=13, error=None):
        a = deepcopy(fixture["expected"]) | dict(id=fixture["id"], compute_units=100, logs=[])
        b = deepcopy(a)
        b["accounts"][1]["data"][64] = wrong_byte
        if error:
            b.update(code=None, runtime_error=error, accounts=deepcopy(fixture["accounts"]))
        return upgrade.compare(self.manifest | {"fixtures": [fixture]}, [a], [b])[0]

    def test_reject_passing_case(self):
        with self.assertRaisesRegex(ValueError, "only failed"):
            minimize.signature(self.result(self.fixture, wrong_byte=12), self.fixture)

    def test_failure_identity_pins_values_and_raw_errors(self):
        original = minimize.signature(self.result(self.fixture), self.fixture)
        self.assertNotEqual(original, minimize.signature(self.result(self.fixture, wrong_byte=14), self.fixture))
        self.assertNotEqual(original, minimize.signature(self.result(self.fixture, error="InstructionError(0, ProgramFailedToComplete)"), self.fixture))
        self.assertEqual(original["differences"]["candidate_vs_expected"][0]["path"],
                         "accounts[" + self.fixture["accounts"][1]["id"] + "].data[64]")

    def test_expected_values_budgets_and_metadata_cannot_be_relaxed(self):
        for mutate in (
            lambda f: f["expected"]["accounts"][1]["data"].__setitem__(64, 13),
            lambda f: f.__setitem__("max_compute_increase", 100),
            lambda f: f["accounts"][0].__setitem__("writable", False),
            lambda f: f["expected"].__setitem__("runtime_error", "changed"),
        ):
            f = deepcopy(self.fixture)
            mutate(f)
            with self.assertRaises(ValueError):
                minimize.validate_projection(self.fixture, f)

    def test_cannot_remove_expected_account_write(self):
        f = deepcopy(self.fixture)
        del f["accounts"][0]
        del f["expected"]["accounts"][0]
        with self.assertRaisesRegex(ValueError, "expected changes"):
            minimize.validate_projection(self.fixture, f)

    def test_cannot_truncate_expected_write(self):
        f = deepcopy(self.fixture)
        f["accounts"][0]["data"] = f["accounts"][0]["data"][:64]
        f["expected"]["accounts"][0]["data"] = f["expected"]["accounts"][0]["data"][:64]
        with self.assertRaisesRegex(ValueError, "expected state change"):
            minimize.validate_projection(self.fixture, f)

    def test_unchanged_suffix_projection_preserves_values(self):
        f = deepcopy(self.fixture)
        f["accounts"][0]["data"] = f["accounts"][0]["data"][:100]
        f["expected"]["accounts"][0]["data"] = f["expected"]["accounts"][0]["data"][:100]
        minimize.validate_projection(self.fixture, f)

    def test_explicit_candidate_contract_also_protected(self):
        self.fixture["candidate_expected"] = deepcopy(self.fixture["expected"])
        self.fixture["candidate_expected"]["accounts"][0]["data"][164] = 7
        f = deepcopy(self.fixture)
        f["accounts"][0]["data"] = f["accounts"][0]["data"][:100]
        for e in minimize.expectations(f):
            e["accounts"][0]["data"] = e["accounts"][0]["data"][:100]
        with self.assertRaisesRegex(ValueError, "expected state change"):
            minimize.validate_projection(self.fixture, f)

    def test_instruction_cannot_gain_bytes_or_nonzero_values(self):
        for data in ([3, 6] + [0] * 7, self.fixture["data"] + [0]):
            with self.assertRaisesRegex(ValueError, "shortened/zeroed"):
                minimize.validate_projection(self.fixture, self.fixture | {"data": data})

    def test_generated_candidates_are_valid_projections_and_strictly_smaller(self):
        for operation, f in minimize.candidates(self.fixture):
            with self.subTest(operation=operation):
                minimize.validate_projection(self.fixture, f)
                upgrade.validate_manifest(self.manifest | {"fixtures": [f]})
                self.assertLess(minimize.score(f), minimize.score(self.fixture))

    def test_search_rejects_new_failure_and_accepts_preserved_failure(self):
        self.fixture["data"] += [1, 2, 3]
        wrong = self.fixture | {"data": []}
        good = self.fixture | {"data": self.fixture["data"][:9]}
        target = minimize.signature(self.result(self.fixture), self.fixture)
        def generate(f):
            if len(f["data"]) == 12:
                yield "wrong", wrong
                yield "good", good
        def evaluate(f, number):
            return self.result(f, error="other error") if not f["data"] else self.result(f)
        with mock.patch.object(minimize, "candidates", generate):
            best, attempts, stop = minimize.search(self.fixture, target, evaluate, 4)
        self.assertEqual(best, good)
        self.assertEqual([a["accepted"] for a in attempts], [False, True])
        self.assertEqual(stop, "search_exhausted")
        self.assertEqual(len(self.fixture["data"]), 12)

    def test_operational_error_aborts_instead_of_becoming_a_preserved_failure(self):
        target = minimize.signature(self.result(self.fixture), self.fixture)
        with self.assertRaisesRegex(RuntimeError, "VM launch failed"):
            minimize.search(self.fixture, target, mock.Mock(side_effect=RuntimeError("VM launch failed")), 2)

    def test_trial_budget_is_honest_and_no_change_is_valid(self):
        target = minimize.signature(self.result(self.fixture), self.fixture)
        def reject(f, n):
            return dict(passed=True)
        best, attempts, stop = minimize.search(self.fixture, target, reject, 1)
        self.assertEqual(best, self.fixture)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(stop, "trial_budget")
        for budget in (0, -1, True, 2049):
            with self.assertRaises(ValueError):
                minimize.search(self.fixture, target, reject, budget)

    def test_account_reordering_and_program_meta_additions_rejected(self):
        f = deepcopy(self.fixture)
        f["accounts"].reverse()
        f["expected"]["accounts"].reverse()
        with self.assertRaisesRegex(ValueError, "reordered"):
            minimize.validate_projection(self.fixture, f)
        with self.assertRaisesRegex(ValueError, "metas"):
            minimize.validate_projection(self.fixture, self.fixture | {"program_accounts": [[1] * 32]})


if __name__ == "__main__":
    unittest.main()
