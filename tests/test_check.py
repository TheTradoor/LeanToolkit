import copy
import struct
import unittest

from check import assess_runs

from fixtures import (CANARY, MASK, OVERFLOW, arithmetic_case, compare, corpus,
                      memcmp_case, oracle, reduce_memcmp)


def runtime_result(case):
    return {**oracle(case), "compute_units": 1, "runtime_error": None,
            "owner_unchanged": True, "executable_unchanged": True}


class OracleTests(unittest.TestCase):
    def test_signed_byte_difference_and_canaries(self):
        case = memcmp_case("late", [7, 1], [7, 2], 2)
        result = oracle(case)
        self.assertEqual(result["data"][4:8], [255] * 4)
        self.assertEqual(result["data"][:4], CANARY[:4])
        self.assertEqual(result["data"][8:], CANARY[8:])

    def test_zero_length_and_ignored_suffix(self):
        for case in (memcmp_case("zero", [255], [0], 0),
                     memcmp_case("suffix", [7, 1], [7, 2], 1)):
            self.assertEqual(oracle(case)["data"][4:8], [0] * 4)

    def test_wide_arithmetic_does_not_wrap_reference(self):
        case = arithmetic_case("wide", 2, MASK, MASK, MASK)
        self.assertEqual(oracle(case)["data"][4:12], [255] * 8)
        for case in (arithmetic_case("overflow", 0, MASK, 1),
                     arithmetic_case("underflow", 1, 0, 1),
                     arithmetic_case("zero-denom", 2, 0, 1, 0),
                     arithmetic_case("wide-overflow", 2, MASK, MASK, 1)):
            result = oracle(case)
            self.assertEqual(result["code"], OVERFLOW)
            self.assertEqual(result["data"], case["state"])

    def test_floor_rounding_and_reserved_opcode(self):
        result = oracle(arithmetic_case("round", 2, 5, 2, 3))
        self.assertEqual(int.from_bytes(bytes(result["data"][4:12]), "little"), 3)
        self.assertEqual(oracle(arithmetic_case("reserved", 3, 5, 2, 3))["code"], 3 << 32)

    def test_maximum_sqrt(self):
        result = oracle(arithmetic_case("sqrt", 4, MASK))
        self.assertEqual(int.from_bytes(bytes(result["data"][4:12]), "little"), (1 << 32) - 1)

    def test_corpus_is_deterministic_and_supported(self):
        self.assertEqual(corpus(1, 8), corpus(1, 8))
        self.assertNotEqual(corpus(1, 8), corpus(2, 8))
        cases = corpus()
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        self.assertTrue(all(c["data"][0] != 3 for c in cases if c["kind"] == "arithmetic"))


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.case = memcmp_case("case", [7, 1], [7, 2], 2)
        self.model = oracle(self.case)
        self.runtime = runtime_result(self.case)

    def test_detects_shared_wrong_answer(self):
        self.model["data"][4:8] = [0] * 4
        self.runtime["data"][4:8] = [0] * 4
        row = compare([self.case], [self.model], [self.runtime])[0]
        self.assertEqual(row["reasons"], ["model_vs_reference", "runtime_vs_reference"])

    def test_detects_canary_damage_and_metadata_changes(self):
        self.runtime["data"][0] ^= 1
        self.runtime["owner_unchanged"] = False
        row = compare([self.case], [self.model], [self.runtime])[0]
        self.assertFalse(row["passed"])
        self.assertIn("unexpected_account_metadata", row["reasons"])

    def test_missing_duplicate_and_unknown_runtime_results_fail(self):
        for results in ([], [self.runtime, self.runtime]):
            with self.assertRaises(ValueError):
                compare([self.case], [self.model], results)
        self.runtime["code"] = None
        self.assertFalse(compare([self.case], [self.model], [self.runtime])[0]["passed"])

    def test_reordered_results_fail(self):
        other = {**self.case, "id": "other"}
        with self.assertRaises(ValueError):
            compare([self.case, other], [self.model, oracle(other)],
                    [runtime_result(other), self.runtime])

    def test_error_requires_unchanged_program_state(self):
        case = {**self.case, "writable": False}
        expected = oracle(case)
        runtime = runtime_result(case)
        runtime["data"][0] ^= 1
        self.assertFalse(compare([case], [expected], [runtime])[0]["passed"])

    def test_reduction_preserves_equal_prefix_failure(self):
        case = memcmp_case("prefix", [7, 7, 7, 3], [7, 7, 7, 5], 64)
        def fails(candidate):
            length = struct.unpack("<Q", bytes(candidate["data"][:8]))[0]
            return (length > 0 and candidate["data"][8] == candidate["data"][72]
                    and oracle(candidate)["data"][4:8] != [0] * 4)
        reduced = reduce_memcmp(copy.deepcopy(case), fails)
        self.assertTrue(fails(reduced))
        self.assertEqual(struct.unpack("<Q", bytes(reduced["data"][:8]))[0], 4)
        self.assertNotEqual(reduced, case)


class ReportPolicyTests(unittest.TestCase):
    def setUp(self):
        self.baseline = dict(mode="baseline", failed=1, proofs=[], failures=[
            dict(id="memcmp/equal-prefix", reasons=["model_vs_runtime"])])
        self.fixed = dict(mode="fixed", failed=0, proofs=[], failures=[])

    def test_baseline_failure_is_not_a_passing_ci_check(self):
        self.assertEqual(assess_runs([self.baseline], "baseline", False), (False, True))

    def test_comparison_requires_reproducing_original_failure(self):
        self.assertEqual(assess_runs([self.baseline, self.fixed], "both", False), (True, True))
        self.baseline["failures"] = []
        self.assertFalse(assess_runs([self.baseline, self.fixed], "both", False)[0])

    def test_strict_policy_rejects_additional_axioms(self):
        self.fixed["proofs"] = [dict(additional_axioms=["unreviewed.assumption"])]
        self.assertTrue(assess_runs([self.fixed], "fixed", False)[0])
        self.assertFalse(assess_runs([self.fixed], "fixed", True)[0])

    def test_fixed_execution_failure_cannot_pass(self):
        self.fixed["failed"] = 1
        self.assertFalse(assess_runs([self.baseline, self.fixed], "both", False)[0])


if __name__ == "__main__":
    unittest.main()
