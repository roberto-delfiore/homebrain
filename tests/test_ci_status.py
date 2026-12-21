"""Tests for scripts/ci_status.py: what counts as a green commit before a release. No network."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import ci_status  # noqa: E402


def run(conclusion, status="completed"):
    return {"status": status, "conclusion": conclusion, "head_branch": "main", "html_url": "https://example.com/1"}


class TestVerdict(unittest.TestCase):
    def test_every_run_of_the_commit_must_pass(self):
        v = ci_status.verdict
        self.assertEqual(v([run("success")]), "passed")
        self.assertEqual(v([run("success"), run("failure")]), "failed")
        self.assertEqual(v([run("success"), run(None, "in_progress")]), "waiting")
        self.assertEqual(v([]), "waiting")  # not pushed, or not started yet

    def test_a_cancelled_run_proves_nothing(self):
        self.assertEqual(ci_status.verdict([run("success"), run("cancelled")]), "passed")
        self.assertEqual(ci_status.verdict([run("cancelled")]), "failed")

    def wait(self, answers, minutes=5):
        with mock.patch.object(ci_status, "git", return_value="git@github.com:ann/homebrain.git"):
            fetch = mock.Mock(side_effect=answers)
            said = []
            return ci_status.wait("abc1234def", minutes, fetch, lambda s: None, said.append), fetch, said

    def test_it_waits_for_the_result_and_survives_a_network_error(self):
        ok, fetch, said = self.wait([OSError("timeout"), [run(None, "queued")], [run("success")]])
        self.assertTrue(ok)
        self.assertEqual(fetch.call_args[0], ("ann/homebrain", "abc1234def"))
        self.assertIn("passed", " ".join(said))

    def test_no_result_in_time_is_not_a_pass(self):
        ok, _, said = self.wait([[]], minutes=0)
        self.assertFalse(ok)
        self.assertIn("no result yet", said[0])


if __name__ == "__main__":
    unittest.main()
