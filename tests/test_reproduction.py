"""Check handoff isolation, deterministic archives, and prerequisite failures."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

from scripts import package_repro, reproduce, sha256_fixtures
import external


class ReproductionTests(unittest.TestCase):
    def test_package_is_deterministic_complete_and_excludes_local_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'source'
            root.mkdir()
            for name in package_repro.ROOT_FILES + ('runner/Cargo.toml', 'runner/Cargo.lock',
                                                    'runner/src/main.rs', '.github/workflows/conformance.yml'):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('test content\n')
            for name in ('.env', 'runner/target/debug/data', 'scripts/__pycache__/private.py',
                         'evidence/local/key.json', '.git/config'):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('must not be packaged')
            a, b = Path(temp) / 'a.zip', Path(temp) / 'b.zip'
            self.assertEqual(package_repro.build(a, root), package_repro.build(b, root))
            with zipfile.ZipFile(a) as archive:
                names = archive.namelist()
                self.assertFalse(any('__pycache__' in n or '.env' in n or '/target/' in n for n in names))
                checksums = archive.read('lean-svm-check/SHA256SUMS').decode().splitlines()
                self.assertEqual(len(checksums) + 1, len(names))
                for line in checksums:
                    digest, name = line.split('  ', 1)
                    self.assertEqual(digest, hashlib.sha256(archive.read('lean-svm-check/' + name)).hexdigest())
            with self.assertRaises(FileExistsError):
                package_repro.build(a, root)

    def test_package_rejects_symbolic_links(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').symlink_to('/etc/hosts')
            with self.assertRaisesRegex(ValueError, 'symbolic links'):
                package_repro.source_files(root)

    def test_missing_tools_fail_preflight_without_running_commands(self):
        with mock.patch('shutil.which', return_value=None), mock.patch('subprocess.run') as run:
            result = reproduce.preflight()
        self.assertEqual(result['status'], 'failed')
        self.assertTrue(any('Missing lake' in item for item in result['problems']))
        run.assert_not_called()

    def test_wrong_toolchain_is_reported_before_build(self):
        result = mock.Mock(returncode=0, stdout='unexpected tool version\n')
        with mock.patch('shutil.which', return_value='/example/tool'), mock.patch('subprocess.run', return_value=result):
            report = reproduce.preflight()
        self.assertTrue(any('Lean 4.36.0' in item for item in report['problems']))
        self.assertTrue(any('Rust 1.95.0' in item for item in report['problems']))

    def test_recorded_sha256_manifest_is_valid_and_reproducible(self):
        manifest, _ = external.load_manifest(sha256_fixtures.DESTINATION)
        self.assertEqual(manifest, sha256_fixtures.manifest())
        self.assertEqual(len(manifest['fixtures']), 154)
        self.assertEqual(max(len(f['data']) for f in manifest['fixtures']), 136)
        self.assertEqual(max(len(f['state']) for f in manifest['fixtures']), 64)

    def test_known_digest_and_slice_order_are_observable(self):
        fixtures = {f['id']: f for f in sha256_fixtures.manifest()['fixtures']}
        for split in range(4):
            self.assertEqual(bytes(fixtures[f'sha256/abc-split-{split}']['expected']['data'][4:36]).hex(),
                             'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
        digest = bytes(fixtures['sha256/reordered']['expected']['data'][4:36])
        self.assertEqual(digest, hashlib.sha256(b'defabc').digest())
        self.assertNotEqual(digest, hashlib.sha256(b'abcdef').digest())


if __name__ == '__main__':
    unittest.main()
