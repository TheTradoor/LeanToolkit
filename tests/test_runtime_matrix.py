import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import accounts
import check
import runtime_matrix as matrix
from scripts.account_fixtures import manifest


class RuntimeMatrixTests(unittest.TestCase):
    def setUp(self):
        self.fixture = manifest()['fixtures'][0]
        self.native = dict(id=self.fixture['id'], **copy.deepcopy(self.fixture['expected']), model_limitations=[])
        self.runtime = dict(id=self.fixture['id'], **copy.deepcopy(self.fixture['expected']),
                            compute_units=73, runtime_error=None)
        self.independent = dict(id=self.fixture['id'], **copy.deepcopy(self.fixture['expected']),
                                compute_units=73, status=0, outcome='success')

    def compare(self, strict=False):
        return matrix.compare(self.fixture, self.native, self.runtime, self.independent, strict)

    def test_matching_three_observations_pass(self):
        self.assertTrue(self.compare(True)['passed'])

    def test_agreement_does_not_override_wrong_expectation(self):
        self.fixture['expected']['accounts'][0]['data'][32] += 1
        row = self.compare()
        self.assertEqual(set(row['reasons']), {'native_model_vs_expected', 'litesvm_vs_expected', 'leansol_vs_expected'})
        self.assertEqual(row['differences']['leansol_vs_expected'][0]['path'], 'accounts[0].data[32]')

    def test_single_runtime_byte_divergence_is_located(self):
        self.independent['accounts'][0]['data'][32] += 1
        row = self.compare()
        self.assertFalse(row['passed'])
        self.assertEqual(row['differences']['leansol_vs_litesvm'][0],
                         dict(path='accounts[0].data[32]', left=46, right=45))

    def test_owner_lamports_and_executable_changes_are_observed(self):
        for field, value in (('owner', [7]*32), ('lamports', 9_000_000), ('executable', True)):
            with self.subTest(field=field):
                original = copy.deepcopy(self.independent)
                self.independent['accounts'][0][field] = value
                self.assertIn('leansol_vs_litesvm', self.compare()['reasons'])
                self.independent = original

    def test_raw_faults_with_same_state_never_count_as_equivalence(self):
        self.runtime.update(code=None, runtime_error='ReadonlyDataModified')
        self.independent.update(code=None, status=14, outcome='account rule')
        row = self.compare()
        self.assertIn('unmapped_runtime_fault', row['reasons'])
        self.assertNotIn('leansol_vs_litesvm', row['differences'])
        self.assertFalse(row['passed'])

    def test_program_error_and_raw_fault_are_distinct(self):
        self.runtime.update(code=2 << 32, runtime_error='InvalidArgument')
        self.independent.update(code=None, status=14, outcome='account rule')
        self.assertIn('leansol_vs_litesvm', self.compare()['reasons'])

    def test_native_model_gap_fails_closed(self):
        self.native['model_limitations'] = ['unmodeled_account_write_permission']
        self.assertIn('native_model_contract_violation', self.compare()['reasons'])

    def test_compute_units_are_optional_explicit_gate(self):
        self.independent['compute_units'] += 1
        self.assertTrue(self.compare()['passed'])
        self.assertEqual(self.compare()['compute_units_delta'], 1)
        self.assertEqual(self.compare(True)['reasons'], ['compute_units_differ'])

    def test_rejects_missing_accounts_wrong_types_and_inconsistent_status(self):
        for mutate in (
            lambda r: r.update(accounts=[]), lambda r: r.update(id='different'),
            lambda r: r.update(code=False), lambda r: r.update(compute_units=True),
            lambda r: r.update(status=9), lambda r: r.update(status=1),
            lambda r: r.update(outcome=''), lambda r: r.update(extra=1),
            lambda r: r['accounts'][0].update(lamports=True),
            lambda r: r['accounts'][0].update(writable=1),
            lambda r: r['accounts'][0].update(data=[True]),
            lambda r: r['accounts'][0].update(address=[0]*32),
        ):
            with self.subTest(mutate=mutate):
                row = copy.deepcopy(self.independent)
                mutate(row)
                with self.assertRaises(ValueError): matrix.validate_observation(row, self.fixture, 'leansol')

    def test_rejects_duplicate_json_and_nonfinite_numbers(self):
        for raw in ('{"code":0,"code":1}', '{"code":NaN}', '{"code":Infinity}'):
            with self.assertRaises(ValueError): matrix.decode(raw)

    def test_diff_preserves_large_integers_and_lengths(self):
        self.assertEqual(matrix.differences(2**63, 2**63+1), [dict(path='', left=2**63, right=2**63+1)])
        self.assertEqual(matrix.differences([1], [1, 2]), [dict(path='.length', left=1, right=2)])
        self.assertTrue(matrix.differences(False, 0))

    def test_command_preserves_flags_and_full_keys_without_shell(self):
        argv = matrix.command(Path('/runner path'), Path('/program path'), self.fixture)
        self.assertEqual(argv[:2], ['/runner path', '/program path'])
        self.assertEqual(argv[3], '09'*32)
        self.assertTrue(argv[4].endswith(':sw'))
        self.assertIn(bytes(self.fixture['accounts'][0]['address']).hex(), argv[4])

    def create_evidence(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        value = manifest()
        value['fixtures'] = [self.fixture]
        check.json_write(path / 'manifest.json', value)
        (path / 'UserFixture.lean').write_text('import LeanSVM\n')
        (path / 'NativeAdapter.lean').write_text('adapter\n')
        (path / 'program.so').write_bytes(b'\x7fELF\x02\x01' + bytes(58))
        (path / 'fixtures.jsonl').write_text(json.dumps({k: self.fixture[k] for k in ('id', 'data', 'accounts')})+'\n')
        (path / 'model.jsonl').write_text(json.dumps(self.native)+'\n')
        (path / 'runtime.jsonl').write_text(json.dumps(self.runtime)+'\n')
        rows = accounts.compare([self.fixture], [self.native], [self.runtime])
        report = dict(format=accounts.FORMAT, target='sbpf-v0', upstream_revision=check.NATIVE_MEMCMP_REVISION,
            runtime='LiteSVM 0.11.0 / Agave 3.1.3; default transaction checks', model_correction='upstream_native',
            compiler_patch_sha256=None, artifact_sha256={name: check.digest(path / name) for name in matrix.INPUTS},
            results=rows, fixture_count=1, passed=1, failed=0, status='passed')
        check.json_write(path / 'report.json', report)
        return path

    def test_existing_evidence_is_recomputed(self):
        path = self.create_evidence()
        self.assertEqual(matrix.load_evidence(path)[0]['fixtures'], [self.fixture])
        report = matrix.decode((path / 'report.json').read_bytes())
        report['results'][0]['passed'] = False
        check.json_write(path / 'report.json', report)
        with self.assertRaisesRegex(ValueError, 'verdict'): matrix.load_evidence(path)

    def test_artifact_corruption_is_rejected(self):
        path = self.create_evidence()
        (path / 'program.so').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'checksum'): matrix.load_evidence(path)

    def test_execution_input_must_match_manifest_even_with_new_hash(self):
        path = self.create_evidence()
        (path / 'fixtures.jsonl').write_text('{}\n')
        report = matrix.decode((path / 'report.json').read_bytes())
        report['artifact_sha256']['fixtures.jsonl'] = check.digest(path / 'fixtures.jsonl')
        check.json_write(path / 'report.json', report)
        with self.assertRaisesRegex(ValueError, 'inputs differ'): matrix.load_evidence(path)

    def test_evidence_outcomes_must_have_exact_order(self):
        path = self.create_evidence()
        self.runtime['id'] = 'wrong'
        (path / 'runtime.jsonl').write_text(json.dumps(self.runtime)+'\n')
        with self.assertRaisesRegex(ValueError, 'ID/order'): matrix.load_evidence(path)

    def test_source_lock_rejects_modified_and_extra_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ('leanc', 'lib', 'rt', 'client'): (root / name).mkdir()
            (root / 'lib/Small.lean').write_text('pinned')
            lock = root / 'lock.json'
            check.json_write(lock, dict(files={'lib/Small.lean': check.digest(root / 'lib/Small.lean')}))
            with patch.object(matrix, 'LOCK', lock):
                matrix.verify_source(root)
                (root / 'lib/Shadow.lean').write_text('extra')
                with self.assertRaisesRegex(ValueError, 'inventory'): matrix.verify_source(root)
                (root / 'lib/Shadow.lean').unlink()
                (root / 'lib/Small.lean').write_text('changed')
                with self.assertRaisesRegex(ValueError, 'source mismatch'): matrix.verify_source(root)

    def test_symlink_evidence_rejected(self):
        path = self.create_evidence()
        (path / 'program.so').rename(path / 'actual.so')
        (path / 'program.so').symlink_to(path / 'actual.so')
        with self.assertRaisesRegex(ValueError, 'regular file'): matrix.load_evidence(path)

    def test_v3_requires_matching_revision_runtime_and_elf_flags(self):
        path = self.create_evidence()
        report = matrix.decode((path / 'report.json').read_bytes())
        report.update(target='sbpf-v3', upstream_revision=check.SBPF_V3_REVISION,
                      runtime=check.runtime_config(check.SBPF_V3_REVISION)['runtime'])
        check.json_write(path / 'report.json', report)
        with self.assertRaisesRegex(ValueError, 'sBPF version 3'): matrix.load_evidence(path)
        binary = bytearray((path / 'program.so').read_bytes()); binary[48] = 3
        (path / 'program.so').write_bytes(binary)
        report['artifact_sha256']['program.so'] = check.digest(path / 'program.so')
        check.json_write(path / 'report.json', report)
        self.assertEqual(matrix.load_evidence(path)[0]['fixtures'], [self.fixture])
        for change in ({'target':'sbpf-v0'}, {'runtime':'LiteSVM 0.11.0'}, {'upstream_revision':'f'*40}):
            with self.subTest(change=change):
                check.json_write(path / 'report.json', report | change)
                with self.assertRaisesRegex(ValueError, 'contract/revision'): matrix.load_evidence(path)

    def test_historical_evidence_cannot_relabel_a_v3_binary(self):
        path = self.create_evidence()
        binary = bytearray((path / 'program.so').read_bytes()); binary[48] = 3
        (path / 'program.so').write_bytes(binary)
        report = matrix.decode((path / 'report.json').read_bytes())
        report['artifact_sha256']['program.so'] = check.digest(path / 'program.so')
        check.json_write(path / 'report.json', report)
        with self.assertRaisesRegex(ValueError, 'sBPF version 0'): matrix.load_evidence(path)

    def test_target_selects_a_separate_pinned_adapter_and_source_lock(self):
        self.assertEqual(matrix.source_contract('sbpf-v0'), (matrix.ADAPTER, matrix.LOCK))
        self.assertEqual(matrix.source_contract('sbpf-v3'), (matrix.ADAPTER_V3, matrix.LOCK_V3))
        with self.assertRaisesRegex(ValueError, 'target'): matrix.source_contract('sbpf-v2')
        v0 = matrix.decode(matrix.LOCK.read_bytes());v3 = matrix.decode(matrix.LOCK_V3.read_bytes())
        self.assertNotEqual(v0['revision'],v3['revision'])
