"""Validate external fixtures and reject misleading comparison results."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import external


class ExternalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'manifest.json'
        self.manifest = json.loads((external.check.ROOT / 'examples/capped-counter/manifest.json').read_text())
        (self.root / 'UserFixture.lean').write_text('namespace UserFixture\nend UserFixture\n')

    def load(self):
        self.path.write_text(json.dumps(self.manifest))
        return external.load_manifest(self.path)

    def test_example_has_twelve_valid_cases(self):
        manifest, source = self.load()
        self.assertEqual(len(manifest['fixtures']), 12)
        self.assertTrue(source)

    def test_rejects_source_traversal(self):
        self.manifest['source'] = '../UserFixture.lean'
        with self.assertRaisesRegex(ValueError, 'source must be'):
            self.load()

    def test_rejects_source_symlink(self):
        source = self.root / 'UserFixture.lean'
        source.rename(self.root / 'elsewhere.lean')
        source.symlink_to(self.root / 'elsewhere.lean')
        with self.assertRaisesRegex(ValueError, 'symbolic link'):
            self.load()

    def test_rejects_entrypoint_injection(self):
        self.manifest['entrypoint'] = 'UserFixture.entrypoint\n#eval 1'
        with self.assertRaisesRegex(ValueError, 'qualified declaration'):
            self.load()

    def test_rejects_duplicate_keys(self):
        self.path.write_text('{"format":1,"format":2}')
        with self.assertRaisesRegex(ValueError, 'duplicate JSON key'):
            external.load_manifest(self.path)

    def test_rejects_duplicate_ids(self):
        self.manifest['fixtures'].append(copy.deepcopy(self.manifest['fixtures'][0]))
        with self.assertRaisesRegex(ValueError, 'distinct'):
            self.load()

    def test_rejects_boolean_byte_and_oversized_data(self):
        for bad in ([True], [0] * 137, [-1], [256], [1.5]):
            with self.subTest(data=bad):
                self.manifest['fixtures'][0]['data'] = bad
                with self.assertRaisesRegex(ValueError, 'bytes'):
                    self.load()

    def test_rejects_unknown_fields(self):
        self.manifest['fixtures'][0]['unexpected'] = 1
        with self.assertRaisesRegex(ValueError, 'expected exactly'):
            self.load()

    def test_failed_transaction_expectation_must_roll_back(self):
        f = self.manifest['fixtures'][0]
        f['expected']['code'] = 24 << 32
        with self.assertRaisesRegex(ValueError, 'preserve initial'):
            self.load()

    def test_rejects_unsupported_errors_and_lamports(self):
        for field, value in [('code', 1), ('code', False), ('lamports', 1), ('lamports', True)]:
            with self.subTest(field=field, value=value):
                original = self.manifest['fixtures'][0]['expected'][field]
                self.manifest['fixtures'][0]['expected'][field] = value
                with self.assertRaises(ValueError):
                    self.load()
                self.manifest['fixtures'][0]['expected'][field] = original

    def outcomes(self):
        fixture = self.manifest['fixtures'][0]
        model = copy.deepcopy(fixture['expected']) | {'id': fixture['id']}
        runtime = model | dict(owner_unchanged=True, executable_unchanged=True, runtime_error=None, compute_units=100)
        return fixture, model, runtime

    def test_matching_model_and_runtime_do_not_override_wrong_expectation(self):
        fixture, model, runtime = self.outcomes()
        fixture['expected']['data'][0] ^= 1
        row = external.compare([fixture], [model], [runtime])[0]
        self.assertFalse(row['passed'])
        self.assertEqual(row['reasons'], ['model_vs_expected', 'runtime_vs_expected'])

    def test_same_return_code_does_not_hide_changed_state(self):
        fixture, model, runtime = self.outcomes()
        runtime['data'] = [0] * len(runtime['data'])
        row = external.compare([fixture], [model], [runtime])[0]
        self.assertEqual(row['reasons'], ['runtime_vs_expected', 'model_vs_runtime'])

    def test_rejects_missing_and_duplicate_runtime_rows(self):
        fixture, model, runtime = self.outcomes()
        for outcomes in ([], [runtime, runtime]):
            with self.assertRaisesRegex(ValueError, 'exactly once'):
                external.compare([fixture], [model], outcomes)

    def test_runtime_error_or_metadata_change_cannot_pass(self):
        for update in ({'code': None}, {'runtime_error': 'unexpected'}, {'owner_unchanged': False}, {'executable_unchanged': False}):
            with self.subTest(update=update):
                fixture, model, runtime = self.outcomes()
                self.assertFalse(external.compare([fixture], [model], [runtime | update])[0]['passed'])

    def test_preserves_a_valid_match(self):
        fixture, model, runtime = self.outcomes()
        self.assertTrue(external.compare([fixture], [model], [runtime])[0]['passed'])


if __name__ == '__main__':
    unittest.main()
