"""Checks on the repository itself: private files stay out of git, and the text follows the writing rules.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "__pycache__"}
# Built from pieces so this file does not contain the words it looks for
PERSONAL = ["del" + "fiore", "@" + "gmail", "/Us" + "ers/del"]
# More words in a local file that is never committed, one per line
_LOCAL = os.path.join(ROOT, ".privacy-words.local")
if os.path.exists(_LOCAL):
    PERSONAL += [w.strip().lower() for w in open(_LOCAL, encoding="utf-8") if w.strip() and not w.startswith("#")]
# The project's own public addresses (the repository and its GitHub Pages guide) are the one place the owner's account name belongs (the one-line installers)
PROJECT_URL = re.compile(r"((github\.com|raw\.githubusercontent\.com)/" + "rob" + "erto-" + "del" + r"fiore|"
                         + "rob" + "erto-" + "del" + r"fiore\.github\.io)/homebrain\b")


def text_files():
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for n in names:
            path = os.path.join(base, n)
            if n.endswith((".py", ".sh", ".ps1", ".md", ".json", ".yml", ".template", ".example", ".txt",
                         ".html", ".css", ".js", ".svg")) or n in ("Makefile",):
                yield path


def ignored(path):
    r = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    return r.returncode == 0


def in_git_work_tree():
    try:
        r = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=ROOT, capture_output=True, text=True)
    except OSError:
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


class TestPrivacy(unittest.TestCase):
    @unittest.skipUnless(in_git_work_tree(), "needs git and a git work tree (not a plain tarball)")
    def test_secrets_and_runtime_state_are_ignored_by_git(self):
        for path in (".env", ".env.bak", "vault/notes.local.md", "vault/.agent/telegram/session.json",
                     "vault/00_inbox/telegram/photo.jpg", "logs/bot.err.log", "state/x"):
            self.assertTrue(ignored(path), f"{path} is not ignored")

    def test_example_env_has_no_real_values(self):
        text = open(os.path.join(ROOT, ".env.example")).read()
        for line in text.splitlines():
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                self.assertEqual(line.split("=", 1)[1].strip(), "")
            if line.startswith("TELEGRAM_CHAT_ID="):
                self.assertEqual(line.split("=", 1)[1].strip(), "")

    def test_no_personal_words_in_any_file(self):
        found = []
        for path in text_files():
            low = PROJECT_URL.sub("", open(path, errors="replace").read().lower())
            found += [f"{os.path.relpath(path, ROOT)}: {w}" for w in PERSONAL if w in low]
        self.assertEqual(found, [])

    def test_no_token_shaped_strings(self):
        pattern = re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")
        found = [os.path.relpath(p, ROOT) for p in text_files() if pattern.search(open(p, errors="replace").read())]
        self.assertEqual(found, [])


class TestWritingRules(unittest.TestCase):
    def test_no_em_dashes(self):
        found = [os.path.relpath(p, ROOT) for p in text_files() if chr(8212) in open(p, errors="replace").read()]
        self.assertEqual(found, [])

    def test_no_bold_in_markdown(self):
        found = [os.path.relpath(p, ROOT) for p in text_files()
                 if p.endswith(".md") and "**" in open(p, errors="replace").read()]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
