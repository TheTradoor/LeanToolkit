"""Keep current model handling separate from historical regression reproduction."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import check
from scripts.ceiling_fixtures import MAX, expected


class RevisionTests(unittest.TestCase):
    def test_native_revision_does_not_apply_historical_model_patch(self):
        with patch.object(check, 'apply_patch') as apply:
            self.assertEqual(check.correct_model(check.NATIVE_MEMCMP_REVISION, Path('.')), 'upstream_native')
            apply.assert_not_called()
            self.assertEqual(check.correct_model(check.REVISION, Path('.')), '0001-memcmp-model.patch')
            apply.assert_called_once_with('0001-memcmp-model.patch', Path('.'))

    def test_native_revision_rejects_misleading_corrected_modes_before_writing(self):
        for mode in ('both', 'fixed'):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, '--mode baseline'):
                check.run(SimpleNamespace(revision=check.NATIVE_MEMCMP_REVISION, mode=mode))

    def test_ceiling_reference_boundaries(self):
        self.assertEqual(expected(7, 9, 3), (0, 21))
        self.assertEqual(expected(7, 9, 4), (0, 16))
        self.assertEqual(expected(MAX, MAX, MAX), (0, MAX))
        self.assertEqual(expected(MAX - 1, MAX - 1, MAX - 2), (24 << 32, None))
        self.assertEqual(expected(0, MAX, 0), (24 << 32, None))
