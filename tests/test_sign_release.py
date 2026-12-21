"""Tests for the checks of scripts/sign_release.py: no signature without them. No key, no network, no real test run."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import sign_release as sr  # noqa: E402


class TestChecksBeforeSigning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.head, self.dirty = "a" * 40, ""
        answers = {"--absolute-git-dir": lambda: tmp.name, "HEAD": lambda: self.head, "--porcelain": lambda: self.dirty}
        for p in (mock.patch.object(sr, "git", lambda *a, **k: answers[a[-1]]()), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def main(self, *args, online=True, tests=0):
        with mock.patch.object(sys, "argv", ["sign_release.py", "--key", "/no/key", *args]), \
                mock.patch.object(sr.ci_status, "wait", return_value=online) as wait, \
                mock.patch.object(sr.subprocess, "run", return_value=mock.Mock(returncode=tests)) as run:
            try:
                sr.main()
                said = ""
            except SystemExit as e:
                said = str(e)
        return said, wait.called, run.called

    def test_signing_asks_for_the_check_first_and_never_waits(self):
        said, waited, ran = self.main()
        self.assertIn("has not been checked", said)
        self.assertFalse(waited or ran)

    def test_after_the_check_signing_goes_on_without_tests(self):
        self.assertEqual(self.main("--check"), ("", True, True))
        said, waited, ran = self.main()
        self.assertIn("No key at", said)  # the next step
        self.assertFalse(waited or ran)

    def test_a_failed_check_or_a_new_commit_is_not_ready(self):
        self.assertIn("Not ready", self.main("--check", online=False)[0])
        self.assertIn("Not ready", self.main("--check", tests=1)[0])
        self.assertIn("has not been checked", self.main()[0])
        self.main("--check")
        self.head = "b" * 40
        self.assertIn("has not been checked", self.main()[0])

    def test_uncommitted_changes_stop_everything(self):
        self.dirty = " M bot/x.py"
        self.assertIn("not clean", self.main("--check")[0])


if __name__ == "__main__":
    unittest.main()
