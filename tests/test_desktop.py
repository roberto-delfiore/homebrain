"""Tests for bot/desktop.py, which copies one file of a profile to the desktop. The desktop is a temporary folder."""
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))
import desktop  # noqa: E402


class DesktopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.own, self.desk = os.path.join(self.root, "profile"), os.path.join(self.root, "Desktop")
        os.makedirs(os.path.join(self.own, ".agent"))
        os.makedirs(self.desk)

    def file(self, *parts, text="new"):
        path = os.path.join(self.root, *parts)
        with open(path, "w") as f:
            f.write(text)
        return path

    def run_main(self, *args, env=None):
        with mock.patch.dict(os.environ, {"HOME": self.root, "USERPROFILE": self.root}), \
                contextlib.redirect_stdout(io.StringIO()):
            return desktop.main(["desktop.py", *args], {"AGENT_PROFILE_DIR": self.own} if env is None else env)

    def read(self, name):
        with open(os.path.join(self.desk, name)) as f:
            return f.read()

    def test_copies_and_never_replaces(self):
        model = self.file("profile", "model.3mf")
        self.file("Desktop", "model.3mf", text="old")
        self.assertEqual(self.run_main(model), 0)
        self.assertEqual(self.run_main(model), 0)
        self.assertEqual([self.read(n) for n in ("model.3mf", "model 2.3mf", "model 3.3mf")], ["old", "new", "new"])

    def test_refuses_the_rest(self):
        for path in (self.file("secret.pdf"), self.file("profile", "run.command"),
                     self.file("profile", ".agent", "chat.txt"), os.path.join(self.own, "missing.pdf")):
            self.assertEqual(self.run_main(path), 2, path)
        self.assertEqual(self.run_main(self.file("profile", "a.pdf"), env={}), 2)
        self.assertEqual(os.listdir(self.desk), [])


if __name__ == "__main__":
    unittest.main()
