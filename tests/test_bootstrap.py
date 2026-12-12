"""Tests for the one-line installers scripts/get.sh and scripts/get.ps1. No network: get.sh runs in dry-run mode,
and get.ps1 (no PowerShell here) gets static checks only.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GET_SH = os.path.join(ROOT, "scripts", "get.sh")
GET_PS1 = os.path.join(ROOT, "scripts", "get.ps1")


class TestGetSh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home")
        self.bin = os.path.join(tmp.name, "bin")
        os.makedirs(self.home)
        os.makedirs(self.bin)
        self.dir = os.path.join(tmp.name, "homebrain")

    def fake_claude(self):
        path = os.path.join(self.bin, "claude")
        with open(path, "w") as f:
            f.write("#!/bin/sh\necho OK\n")
        os.chmod(path, 0o755)

    def run_dry(self, *args, extra=None):
        env = dict(extra or {}, **{"HOME": self.home, "HOMEBRAIN_DIR": self.dir, "HOMEBRAIN_DRY_RUN": "1", "HOMEBRAIN_REF": "v9",
               "PATH": os.pathsep.join([self.bin, os.path.dirname(sys.executable), "/usr/bin", "/bin"])})
        return subprocess.run(["sh", GET_SH, *args], env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=60)

    def test_dry_run_downloads_the_ref_and_starts_the_installer_without_changing_anything(self):
        self.fake_claude()
        r = self.run_dry("--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/archive/v9.tar.gz", r.stdout)
        self.assertIn(f"would run: cd {self.dir} && ", r.stdout)
        self.assertIn("install.py --yes", r.stdout)
        self.assertFalse(os.path.exists(self.dir))

    def test_unattended_mode_passes_yes_and_asks_nothing(self):
        self.fake_claude()
        r = self.run_dry(extra={"HOMEBRAIN_YES": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("install.py --yes", r.stdout)
        r = self.run_dry("--yes")
        self.assertEqual(r.stdout.count("--yes"), 1)  # not added twice
        r = self.run_dry(extra={"HOMEBRAIN_YES": "1", "HOME": self.home})
        os.remove(os.path.join(self.bin, "claude"))
        r = self.run_dry(extra={"HOMEBRAIN_YES": "1"})
        self.assertIn("unattended", r.stdout)

    def test_messages_follow_the_system_language(self):
        self.fake_claude()
        r = self.run_dry(extra={"LANG": "it_IT.UTF-8"})
        self.assertIn("== Installazione", r.stdout)
        self.assertIn("trovato", r.stdout)

    def test_missing_claude_runs_the_official_installer_and_asks_to_log_in(self):
        r = self.run_dry()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("would run: sh -c curl -fsSL https://claude.ai/install.sh | bash", r.stdout)
        self.assertIn("open claude to log in", r.stdout)
        self.assertNotIn("== Download", r.stdout)

    def test_a_git_clone_is_left_to_git(self):
        self.fake_claude()
        os.makedirs(os.path.join(self.dir, ".git"))
        r = self.run_dry()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("is a git clone", r.stdout)
        self.assertNotIn("tar.gz", r.stdout)

    def test_everything_runs_from_one_function_and_reads_the_terminal(self):
        text = open(GET_SH).read()
        self.assertTrue(text.rstrip().endswith('main "$@"'))
        self.assertIn("</dev/tty", text)
        self.assertTrue(os.access(GET_SH, os.X_OK))


class TestGetPs1(unittest.TestCase):
    text = open(GET_PS1).read()

    def test_installs_python_for_the_user_only_and_never_closes_the_window(self):
        self.assertIn("winget install -e --id Python.Python.3.12 --scope user", self.text)
        self.assertIn("https://claude.ai/install.ps1", self.text)
        # `exit` inside `irm | iex` would close the person's PowerShell window
        self.assertIsNone(re.search(r"^\s*exit\b", self.text, re.M))
        self.assertTrue(self.text.rstrip().endswith("Install-Homebrain @args"))

    def test_git_is_left_to_the_setup_and_never_stops_the_bootstrap(self):
        # install.py adds Git for Windows (PortableGit, no admin); without it Claude Code uses PowerShell
        self.assertNotIn("Git.Git", self.text)
        self.assertIn("adds Git for Windows", self.text)

    def test_only_ascii_so_a_saved_copy_reads_the_same_in_windows_powershell(self):
        self.assertTrue(self.text.isascii())

    def test_unattended_mode_and_a_new_line_after_the_login(self):
        self.assertIn("$env:HOMEBRAIN_YES -eq '1'", self.text)
        self.assertIn("install.py @passed", self.text)
        after = self.text[self.text.index("& (Join-Path $local 'claude.exe')"):]
        self.assertTrue(after.split("\n")[1].strip().startswith("Write-Host ''"))

    def test_braces_and_parentheses_balance(self):
        code = re.sub(r"'[^']*'|\"[^\"]*\"|#.*", "", self.text)
        for a, b in ("{}", "()"):
            self.assertEqual(code.count(a), code.count(b), a + b)

    def test_both_scripts_take_the_same_settings(self):
        sh = open(GET_SH).read()
        for name in ("HOMEBRAIN_DIR", "HOMEBRAIN_REF", "HOMEBRAIN_DRY_RUN", "HOMEBRAIN_REPO", "HOMEBRAIN_LANG",
                     "HOMEBRAIN_YES"):
            self.assertIn(name, sh)
            self.assertIn(name, self.text)


if __name__ == "__main__":
    unittest.main()
