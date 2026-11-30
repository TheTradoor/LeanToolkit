import copy
import json
from pathlib import Path
import tempfile
import unittest

import accounts
from scripts.account_fixtures import manifest


class AccountContractTests(unittest.TestCase):
    def write_manifest(self, value):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / 'UserFixture.lean').write_text('import LeanSVM\n')
        path = root / 'manifest.json'
        path.write_text(json.dumps(value))
        return path

    def test_generated_fixture_contract(self):
        value = manifest()
        actual, _ = accounts.load_manifest(self.write_manifest(value))
        self.assertEqual(actual, value)
        self.assertEqual(len(actual['fixtures']), 41)

    def test_rejects_ambiguous_and_unsupported_inputs(self):
        def duplicate_account(f): f['accounts'].append(copy.deepcopy(f['accounts'][0]))
        def executable(f): f['accounts'][0]['executable'] = True
        def bool_lamports(f): f['accounts'][0]['lamports'] = True
        def bad_key(f): f['accounts'][0]['address'][0] ^= 1
        def short_owner(f): f['accounts'][0]['owner'].pop()
        def string_flag(f): f['accounts'][0]['signer'] = 'true'
        def extra_field(f): f['accounts'][0]['private_key'] = 'untrusted'
        def incomplete(f): f['expected']['accounts'] = []
        def changed_metadata(f): f['expected']['accounts'][0]['owner'] = [7]*32
        def resize(f): f['expected']['accounts'][0]['data'].append(0)
        def failure_mutation(f): f['expected']['code'] = 2 << 32
        def bool_code(f): f['expected']['code'] = False
        for mutate in (duplicate_account, executable, bool_lamports, bad_key, short_owner, string_flag,
                       extra_field, incomplete, changed_metadata, resize, failure_mutation, bool_code):
            with self.subTest(mutate=mutate.__name__):
                value = manifest()
                mutate(value['fixtures'][0])
                with self.assertRaises(ValueError): accounts.load_manifest(self.write_manifest(value))

    def test_duplicate_json_key_and_symlink_rejected(self):
        path = self.write_manifest(manifest())
        path.write_text(path.read_text().replace('"format":', '"format":"duplicate", "format":', 1))
        with self.assertRaisesRegex(ValueError, 'duplicate JSON key'): accounts.load_manifest(path)
        path = self.write_manifest(manifest())
        source = path.parent / 'UserFixture.lean'
        source.rename(path.parent / 'actual.lean')
        source.symlink_to(path.parent / 'actual.lean')
        with self.assertRaises(ValueError): accounts.load_manifest(path)

    def outcomes(self):
        fixtures = manifest()['fixtures'][:1]
        native = [dict(id=fixtures[0]['id'], **copy.deepcopy(fixtures[0]['expected']), model_limitations=[])]
        runtime = [dict(id=fixtures[0]['id'], **copy.deepcopy(fixtures[0]['expected']), runtime_error=None)]
        return fixtures, native, runtime

    def test_matching_expected_state_passes(self):
        fixtures, native, runtime = self.outcomes()
        self.assertTrue(accounts.compare(fixtures, native, runtime)[0]['passed'])

    def test_wrong_expected_state_cannot_pass_through_agreement(self):
        fixtures, native, runtime = self.outcomes()
        fixtures[0]['expected']['accounts'][0]['data'][32] += 1
        row = accounts.compare(fixtures, native, runtime)[0]
        self.assertEqual(row['reasons'], ['model_vs_expected', 'runtime_vs_expected'])

    def test_runtime_fault_is_not_a_program_error(self):
        fixtures, native, runtime = self.outcomes()
        runtime[0].update(code=None, runtime_error='ReadonlyDataModified')
        row = accounts.compare(fixtures, native, runtime)[0]
        self.assertFalse(row['passed'])
        self.assertIn('unexpected_runtime_error', row['reasons'])

    def test_model_limitations_fail_closed(self):
        fixtures, native, runtime = self.outcomes()
        native[0]['model_limitations'] = ['unmodeled_account_write_permission']
        self.assertEqual(accounts.compare(fixtures, native, runtime)[0]['reasons'], ['model_contract_violation'])

    def test_every_account_and_its_metadata_are_compared(self):
        fixtures = [next(f for f in manifest()['fixtures'] if f['id'] == 'two/extra-read-only-preserved')]
        native = [dict(id=fixtures[0]['id'], **copy.deepcopy(fixtures[0]['expected']), model_limitations=[])]
        runtime = [dict(id=fixtures[0]['id'], **copy.deepcopy(fixtures[0]['expected']), runtime_error=None)]
        for key, value in [('lamports', 1234), ('owner', [5]*32), ('executable', True), ('data', [1])]:
            altered = copy.deepcopy(runtime)
            altered[0]['accounts'][2][key] = value
            self.assertFalse(accounts.compare(fixtures, native, altered)[0]['passed'])

    def test_missing_extra_and_reordered_execution_records_rejected(self):
        fixtures, native, runtime = self.outcomes()
        for altered in ([], runtime*2, [runtime[0] | {'id':'other'}]):
            with self.assertRaises(ValueError): accounts.compare(fixtures, native, altered)


if __name__ == '__main__': unittest.main()
