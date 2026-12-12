"""Tests for bot/printer.py, which prints one PDF or image. No printer is used: the commands are mocked."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))
import printer  # noqa: E402


class TestPrinter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.realpath(self.tmp.name)
        self.own = os.path.join(self.root, "profiles", "ana")
        os.makedirs(self.own)
        self.ticket = self.touch(self.root, "ticket.pdf")
        self.label = self.touch(self.own, "label.png")
        self.which = mock.patch.object(printer.shutil, "which", return_value="/usr/bin/x")
        self.which.start()
        self.addCleanup(self.which.stop)

    def touch(self, folder, name):
        path = os.path.join(folder, name)
        with open(path, "w") as f:
            f.write("x")
        return path

    def run_main(self, path, env=None, platform="darwin", returncode=0):
        done = subprocess.CompletedProcess([], returncode, stdout="", stderr="no printer")
        out = io.StringIO()
        with mock.patch.object(printer.subprocess, "run", return_value=done) as run, redirect_stdout(out):
            code = printer.main(["printer.py", path], env or {}, platform)
        return code, run, out.getvalue()

    def test_each_platform_has_its_way(self):
        mac = printer.command_for("/a/b.pdf", "darwin")
        self.assertEqual(mac[0], "osascript")
        self.assertIn("without print dialog", mac[2])
        self.assertEqual(mac[-1], "/a/b.pdf")
        self.assertEqual(printer.command_for("/a/b.pdf", "linux"), ["lp", "/a/b.pdf"])
        self.assertIsNone(printer.command_for("C:/a/b.pdf", "win32"))

    def test_the_owner_prints_any_pdf_or_image(self):
        code, run, out = self.run_main(self.ticket)
        self.assertEqual(code, 0)
        self.assertEqual(run.call_args_list[0].args[0][-1], self.ticket)
        self.assertEqual(run.call_args_list[1].args[0], ["lpstat", "-o"])
        self.assertIn("sent to the printer", out)

    def test_linux_uses_lp(self):
        code, run, _ = self.run_main(self.ticket, platform="linux")
        self.assertEqual(code, 0)
        self.assertEqual(run.call_args_list[0].args[0], ["lp", self.ticket])

    def test_windows_uses_startfile(self):
        out = io.StringIO()
        with mock.patch.object(printer.os, "startfile", create=True) as start, \
                mock.patch.object(printer.subprocess, "run") as run, redirect_stdout(out):
            code = printer.main(["printer.py", self.ticket], {}, "win32")
        self.assertEqual(code, 0)
        start.assert_called_once_with(self.ticket, "print")
        run.assert_not_called()
        self.assertIn("not shown", out.getvalue())

    def test_windows_without_a_program_for_the_file(self):
        with mock.patch.object(printer.os, "startfile", create=True, side_effect=OSError("no association")), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(printer.main(["printer.py", self.ticket], {}, "win32"), 1)

    def test_a_missing_lp_is_said_plainly(self):
        with mock.patch.object(printer.shutil, "which", return_value=None):
            code, run, out = self.run_main(self.ticket, platform="linux")
        self.assertEqual(code, 1)
        run.assert_not_called()
        self.assertIn("lp is not installed", out)

    def test_a_failed_job_is_reported(self):
        code, _, out = self.run_main(self.ticket, returncode=1)
        self.assertEqual(code, 1)
        self.assertIn("no printer", out)

    def test_only_pdfs_and_images(self):
        for name in ("notes.md", "script.sh", "missing.pdf"):
            path = os.path.join(self.root, name)
            if name != "missing.pdf":
                self.touch(self.root, name)
            code, run, out = self.run_main(path)
            self.assertEqual(code, 2, name)
            run.assert_not_called()

    def test_a_profile_prints_only_from_its_own_folder(self):
        env = {"AGENT_PROFILE_DIR": self.own, "AGENT_VAULT_DIR": self.root}
        self.assertEqual(self.run_main(self.label, env)[0], 0)
        code, run, out = self.run_main(self.ticket, env)
        self.assertEqual(code, 2)
        run.assert_not_called()
        self.assertIn("inside your own folder", out)
        link = os.path.join(self.own, "ticket.pdf")
        os.symlink(self.ticket, link)
        self.assertEqual(self.run_main(link, env)[0], 2)

    def test_a_profile_without_its_folder_is_refused(self):
        code, run, _ = self.run_main(self.ticket, {"AGENT_VAULT_DIR": self.root})
        self.assertEqual(code, 2)
        run.assert_not_called()

    def test_usage(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(printer.main(["printer.py"], {}, "darwin"), 2)
            self.assertEqual(printer.main(["printer.py", "a.pdf", "b.pdf"], {}, "darwin"), 2)


if __name__ == "__main__":
    unittest.main()
