"""Exercise the real Lean executable at trust boundaries and integer limits."""
from copy import deepcopy
import json
import subprocess
import unittest
from unittest.mock import patch

import lean_checker as checker
from scripts.token_upgrade_fixtures import manifest


class LeanCheckerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = checker.ensure_checker()

    def case(self):
        f = manifest()["fixtures"][0]
        observed = deepcopy(f["expected"]) | dict(id=f["id"], compute_units=100, logs=[])
        return dict(id=f["id"], expected=deepcopy(f["expected"]),
                    candidate_expected=deepcopy(f["expected"]), baseline=deepcopy(observed),
                    candidate=deepcopy(observed), max_compute_units=200000, max_compute_increase=0)

    def run_case(self, c):
        return checker.check_cases("upgrade", [c])[0]

    def test_decrease_and_exact_inclusive_compute_boundaries(self):
        c = self.case()
        for before, after, budget, limit, passed in (
                (100, 99, 0, 99, True), (100, 101, 1, 101, True),
                (100, 102, 1, 102, False), (100, 100, 0, 99, False),
                (0, 1400000, 1400000, 1400000, True)):
            with self.subTest(before=before, after=after, budget=budget, limit=limit):
                c['baseline']['compute_units'] = before
                c['candidate']['compute_units'] = after
                c.update(max_compute_increase=budget, max_compute_units=limit)
                self.assertIs(self.run_case(c)['passed'], passed)

    def test_u64_precision_and_every_account_field_are_preserved(self):
        for field, value in [('lamports', 2**64-1), ('data', [0]), ('owner', [17]*32),
                             ('executable', True), ('signer', False), ('writable', False),
                             ('id', 'changed'), ('address', [18]*32)]:
            with self.subTest(field=field):
                c = self.case()
                before = c['candidate']['accounts'][0][field]
                if before == value:
                    value = not value if type(value) is bool else value
                c['candidate']['accounts'][0][field] = value
                self.assertEqual(self.run_case(c)['reasons'], ['candidate_vs_expected'])
        c = self.case()
        for obs in ('expected', 'candidate_expected', 'baseline', 'candidate'):
            c[obs]['accounts'][0]['lamports'] = 2**64-1
        self.assertTrue(self.run_case(c)['passed'])
        c['candidate']['accounts'][0]['lamports'] -= 1
        self.assertFalse(self.run_case(c)['passed'])

    def test_return_data_program_and_payload_both_matter(self):
        for changed in ('program_id', 'data'):
            c = self.case()
            for obs in ('expected', 'candidate_expected', 'baseline', 'candidate'):
                c[obs]['return_data'] = dict(program_id=[4]*32, data=[1, 2, 3])
            self.assertTrue(self.run_case(c)['passed'])
            c['candidate']['return_data'][changed][0] ^= 1
            self.assertEqual(self.run_case(c)['reasons'], ['candidate_vs_expected'])

    def test_candidate_override_cannot_weaken_baseline(self):
        c = self.case()
        c['candidate']['accounts'][0]['data'][0] ^= 1
        c['candidate_expected']['accounts'][0]['data'][0] ^= 1
        self.assertTrue(self.run_case(c)['passed'])
        c['baseline']['accounts'][0]['data'][0] ^= 1
        self.assertEqual(self.run_case(c)['reasons'], ['baseline_vs_expected'])

    def test_raw_fault_labels_are_compared_not_just_null_codes(self):
        c = self.case()
        for obs in ('expected', 'candidate_expected', 'baseline', 'candidate'):
            c[obs].update(code=None, runtime_error='ReadonlyDataModified')
        self.assertTrue(self.run_case(c)['passed'])
        c['candidate']['runtime_error'] = 'ProgramFailedToComplete'
        self.assertEqual(self.run_case(c)['reasons'], ['candidate_vs_expected'])

    def test_protocol_rejects_types_bounds_unknown_fields_and_identity(self):
        mutations = [
            lambda c: c['candidate'].update(compute_units=True),
            lambda c: c.update(max_compute_increase=-1),
            lambda c: c.update(max_compute_units=0),
            lambda c: c['candidate'].update(id='different'),
            lambda c: c['candidate']['accounts'][0].update(lamports=2**64),
            lambda c: c['candidate']['accounts'][0].update(lamports=True),
            lambda c: c['candidate']['accounts'][0].update(writable=1),
            lambda c: c['candidate']['accounts'][0].update(data=[256]),
            lambda c: c['candidate']['accounts'][0].update(owner=[0]),
            lambda c: c['candidate']['accounts'][0].update(hidden=True),
            lambda c: c['candidate'].update(return_data={'program_id': [0]*32, 'data': [], 'extra': 1}),
        ]
        for mutation in mutations:
            c = self.case()
            mutation(c)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.run_case(c)
        for cases in ([], [self.case(), self.case()]):
            with self.assertRaises(ValueError): checker.check_cases('upgrade', cases)
        with self.assertRaises(ValueError): checker.check_cases('unknown', [self.case()])

    def test_direct_executable_reports_invalid_input_without_a_verdict(self):
        for data in ('{', '{}', json.dumps({'protocol': checker.PROTOCOL, 'profile': 'upgrade', 'cases': []})):
            result = subprocess.run([str(self.binary)], input=data, text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, '')

    def test_preserves_existing_25000_case_portable_limit(self):
        cases = []
        for i in range(25000):
            state = dict(code=0, data=[], lamports=0)
            cases.append(dict(id=f'large/{i}', expected=state,
                model=state | dict(id=f'large/{i}'), runtime=state | dict(id=f'large/{i}',
                    owner_unchanged=True, executable_unchanged=True, runtime_error=None)))
        rows = checker.check_cases('builtin', cases)
        self.assertEqual(len(rows), 25000)
        self.assertTrue(all(r['passed'] for r in rows))
        cases.append(cases[-1] | dict(id='too-many'))
        with self.assertRaises(ValueError): checker.check_cases('builtin', cases)

    def test_unavailable_crashed_and_malformed_checker_never_fall_back(self):
        with patch.object(checker, 'ensure_checker', side_effect=RuntimeError('missing checker')):
            with self.assertRaises(RuntimeError): self.run_case(self.case())
        with patch.object(checker, 'ensure_checker', return_value=self.binary):
            with patch.object(checker.subprocess, 'run', side_effect=subprocess.TimeoutExpired('checker', 120)):
                with self.assertRaises(RuntimeError): self.run_case(self.case())
            for output in ('{}', '{"protocol":"leantoolkit/verdict-v1","results":[]}', 'not json'):
                with patch.object(checker.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, output, '')):
                    with self.assertRaises(RuntimeError): self.run_case(self.case())


if __name__ == '__main__':
    unittest.main()
