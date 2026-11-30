"""Exercise fresh and reused worktrees with real Git and no network access."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import check


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / "upstream"
        self.source.mkdir()
        self.git("init", "--quiet")
        self.git("config", "user.name", "Conformance test")
        self.git("config", "user.email", "test@example.invalid")
        for name in ("lakefile.toml", "LeanSVM/Runtime.lean", "scripts/build-and-test.sh",
                     "svm-runner/src/main.rs", "README.md"):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("reference\n")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "Reference fixture")
        self.reference = self.git("rev-parse", "HEAD")
        (self.source / "LeanSVM/Runtime.lean").write_text("candidate\n")
        self.git("commit", "--quiet", "-am", "Candidate fixture")
        self.candidate = self.git("rev-parse", "HEAD")
        self.root = self.base / "harness"
        (self.root / "overlay").mkdir(parents=True)
        (self.root / "overlay/Conformance.lean").write_text("-- fixture overlay\n")
        self.work = self.root / ".work/upstream"
        for name, value in (("ROOT", self.root), ("WORK", self.work),
                            ("SUPPORTED_REVISIONS", (self.reference, self.candidate))):
            mock = patch.object(check, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        mock = patch.object(check, "apply_patch")
        mock.start()
        self.addCleanup(mock.stop)

    def git(self, *args, cwd=None):
        return subprocess.check_output(["git", *args], cwd=cwd or self.source,
                                       text=True, stderr=subprocess.STDOUT).strip()

    def prepare(self, revision, name):
        output = self.base / name
        output.mkdir()
        check.prepare(str(self.source), output, revision)

    def test_fresh_clone_checks_out_pinned_revision_before_restoring_files(self):
        self.prepare(self.reference, "first")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.work), self.reference)
        self.assertEqual((self.work / "LeanSVM/Runtime.lean").read_text(), "reference\n")
        self.assertTrue((self.work / "svm-runner/src/main.rs").is_file())
        self.assertEqual((self.work / "Conformance.lean").read_text(), "-- fixture overlay\n")

    def test_reused_checkout_switches_revision_without_duplicating_overlay(self):
        self.prepare(self.reference, "first")
        self.prepare(self.candidate, "second")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.work), self.candidate)
        self.assertEqual((self.work / "LeanSVM/Runtime.lean").read_text(), "candidate\n")
        self.assertEqual((self.work / "lakefile.toml").read_text().count('name = "Conformance"'), 1)

    def test_unrelated_tracked_edits_are_preserved_and_block_revision_switch(self):
        self.prepare(self.reference, "first")
        path = self.work / "README.md"
        path.write_text("user changes\n")
        with self.assertRaisesRegex(RuntimeError, "unexpected tracked modifications"):
            self.prepare(self.candidate, "second")
        self.assertEqual(path.read_text(), "user changes\n")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.work), self.reference)


if __name__ == "__main__":
    unittest.main()
