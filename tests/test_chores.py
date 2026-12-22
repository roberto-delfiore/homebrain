"""Tests for automations/chores.py (autosave, backup, heartbeat, lint). Standard library only, no network.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import importlib.util
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "automations"))
import setup_helper as helper  # noqa: E402

spec = importlib.util.spec_from_file_location("agent_chores", os.path.join(ROOT, "automations", "chores.py"))
chores = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chores)

# Built piece by piece so that this file itself never holds a complete fake secret
FAKE_IBAN = "IT60" + "X054" + "2811101" + "000000123456"
FAKE_TAX_CODE = "RSS" + "MRA" + "80A01" + "H501" + "U"


class VaultCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.vault = os.path.join(self.dir, "vault")
        os.makedirs(self.vault)
        self.sent = []
        patcher = mock.patch.object(chores, "notify", lambda env, text: self.sent.append(text) or True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, rel, text):
        path = os.path.join(self.vault, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def log(self):
        return open(os.path.join(self.vault, ".agent", "chores.log")).read()

    def git_init(self):
        for cmd in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"],
                    ["config", "user.name", "Test"], ["config", "commit.gpgsign", "false"]):
            subprocess.run(["git", *cmd], cwd=self.vault, check=True, capture_output=True)

    def commits(self):
        r = subprocess.run(["git", "log", "--format=%s"], cwd=self.vault, capture_output=True, text=True)
        return r.stdout.split("\n")[:-1] if r.returncode == 0 else []


@unittest.skipUnless(shutil.which("git"), "needs git")
class TestAutosave(VaultCase):
    def setUp(self):
        super().setUp()
        self.git_init()

    def test_commits_new_files_and_keeps_them_local_without_a_remote(self):
        self.write("01_wiki/a.md", "hello")
        self.assertEqual(chores.autosave(self.vault, {}, "2026-11-25"), 0)
        self.assertEqual(self.commits(), ["chore: autosave 2026-11-25 (1 files)"])
        self.assertIn("no remote", self.log())

    def test_nothing_to_commit_makes_no_commit(self):
        self.write("a.md", "hello")
        chores.autosave(self.vault, {}, "2026-11-25")
        self.assertEqual(chores.autosave(self.vault, {}, "2026-11-26"), 0)
        self.assertEqual(len(self.commits()), 1)
        self.assertIn("nothing to commit", self.log())

    def test_its_own_log_and_the_chat_state_are_never_committed(self):
        self.write("a.md", "hello")
        self.write(".agent/telegram/chat.jsonl", "private chat")
        chores.autosave(self.vault, {}, "2026-11-25")
        files = subprocess.run(["git", "ls-files"], cwd=self.vault, capture_output=True, text=True).stdout.split()
        self.assertEqual(files, ["a.md"])

    def test_an_iban_blocks_the_commit_and_warns_you(self):
        self.write("02_ops/bank.md", f"My account is {FAKE_IBAN}")
        self.assertEqual(chores.autosave(self.vault, {}, "2026-11-25"), 1)
        self.assertEqual(self.commits(), [])
        self.assertIn("BLOCKED", self.log())
        self.assertIn("02_ops/bank.md", self.sent[0])
        self.assertNotIn(FAKE_IBAN, self.sent[0] + self.log())

    def test_a_tax_code_or_a_key_blocks_the_commit(self):
        for text in (f"code {FAKE_TAX_CODE}", "key sk-" + "a1" * 15):
            self.write("note.md", text)
            self.assertEqual(chores.autosave(self.vault, {}, "2026-11-25"), 1, text)

    def test_the_block_leaves_nothing_staged(self):
        self.write("note.md", FAKE_IBAN)
        chores.autosave(self.vault, {}, "2026-11-25")
        staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=self.vault,
                                capture_output=True, text=True).stdout
        self.assertEqual(staged, "")

    def test_local_files_may_hold_secrets(self):
        self.write("bank.local.md", FAKE_IBAN)
        self.assertEqual(chores.find_secrets(self.vault, ["bank.local.md"]), [])

    def test_a_folder_that_is_not_a_repository_is_reported(self):
        shutil.rmtree(os.path.join(self.vault, ".git"))
        self.assertEqual(chores.autosave(self.vault, {}, "2026-11-25"), 1)
        self.assertIn("not a git repository", self.log())

    def test_a_failing_push_is_reported(self):
        remote = os.path.join(self.dir, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", remote], check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "origin", remote], cwd=self.vault, check=True)
        shutil.rmtree(remote)
        self.write("a.md", "hello")
        self.assertEqual(chores.autosave(self.vault, {}, "2026-11-25"), 1)
        self.assertIn("push failed", self.log())
        self.assertIn("push failed", self.sent[0])

    def test_a_working_push_is_logged(self):
        remote = os.path.join(self.dir, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", remote], check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "origin", remote], cwd=self.vault, check=True)
        subprocess.run(["git", "config", "push.autoSetupRemote", "true"], cwd=self.vault, check=True)
        self.write("a.md", "hello")
        self.assertEqual(chores.autosave(self.vault, {}, "2026-11-25"), 0)
        self.assertIn("pushed", self.log())


class TestBackup(VaultCase):
    def test_without_git_the_autosave_skips_and_the_backup_still_works(self):
        self.write("01_wiki/a.md", "hello")
        with mock.patch.object(chores.portable, "find_git", return_value=""):
            self.assertEqual(chores.autosave(self.vault, {}, "2026-11-25"), 0)
            self.assertEqual(chores.git(self.vault, "status").returncode, 127)  # never raises
            target = os.path.join(self.dir, "backups")
            self.assertEqual(chores.backup(self.vault, {"BACKUP_DIR": target}), 0)
        self.assertIn("autosave: git is not installed, skipped", self.log())
        self.assertIn("backup: ok", self.log())
        self.assertEqual(self.sent, [])

    def test_without_backup_dir_it_is_skipped(self):
        self.assertEqual(chores.backup(self.vault, {}), 0)
        self.assertIn("skipped", self.log())

    def test_copies_the_vault_without_git_or_chat_state(self):
        self.write("01_wiki/a.md", "hello")
        self.write(".agent/telegram/chat.jsonl", "private chat")
        os.makedirs(os.path.join(self.vault, ".git"))
        target = os.path.join(self.dir, "backups")
        self.assertEqual(chores.backup(self.vault, {"BACKUP_DIR": target}), 0)
        copy = os.path.join(target, os.listdir(target)[0])
        self.assertTrue(os.path.exists(os.path.join(copy, "01_wiki", "a.md")))
        self.assertFalse(os.path.exists(os.path.join(copy, ".git")))
        self.assertFalse(os.path.exists(os.path.join(copy, ".agent", "telegram")))

    def test_keeps_only_the_last_copies(self):
        self.write("a.md", "x")
        target = os.path.join(self.dir, "backups")
        for day in range(1, 10):
            os.makedirs(os.path.join(target, f"vault-2020-01-0{day}"))
        chores.backup(self.vault, {"BACKUP_DIR": target}, keep=3)
        self.assertEqual(len(os.listdir(target)), 3)
        self.assertIn(f"vault-{date.today().isoformat()}", os.listdir(target))

    def test_a_folder_inside_the_vault_is_refused(self):
        self.assertEqual(chores.backup(self.vault, {"BACKUP_DIR": os.path.join(self.vault, "b")}), 1)
        self.assertFalse(os.path.exists(os.path.join(self.vault, "b")))


class TestHeartbeat(VaultCase):
    TODAY = date(2026, 11, 25)
    NOTE = ("# Deadlines\n- [ ] 2026-11-25 Pay the rent, 650.00 EUR\n- [ ] 2026-11-25 Electricity, direct debit\n"
            "- [x] 2026-11-25 Phone plan\n- [ ] 2026-11-26 Tomorrow's thing\n- [ ] 2026-11-25 Standing order for gas\n")

    def test_the_assistant_remembers_what_the_automations_sent(self):
        state = os.path.join(self.vault, ".agent/telegram")
        os.makedirs(state, exist_ok=True)
        self.assertTrue(chores.tell(self.vault, {}, "The water bill is due today"))
        entry = json.loads(open(os.path.join(state, "chat.jsonl")).read().splitlines()[-1])
        self.assertEqual(entry["claude"], "The water bill is due today")
        self.assertTrue(entry["user"].startswith("[note from the system"))  # never counted as the person writing
        self.assertTrue(os.path.exists(os.path.join(state, "handoff_pending")))

    def test_a_message_that_was_not_sent_is_not_remembered(self):
        state = os.path.join(self.vault, ".agent/telegram")
        os.makedirs(state, exist_ok=True)
        with mock.patch.object(chores, "notify", lambda env, text: False):
            self.assertFalse(chores.tell(self.vault, {}, "hi"))
        self.assertFalse(os.path.exists(os.path.join(state, "chat.jsonl")))

    def test_lists_only_open_items_of_today_without_direct_debits(self):
        self.write("02_ops/finance/deadlines.md", self.NOTE)
        self.assertEqual(chores.heartbeat(self.vault, {}, self.TODAY), 0)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("- Pay the rent, 650.00 EUR", self.sent[0])
        for left_out in ("Electricity", "Phone", "Tomorrow", "gas"):
            self.assertNotIn(left_out, self.sent[0])
        self.assertIn("this one", self.sent[0])

    def test_silent_when_nothing_is_open(self):
        self.write("02_ops/finance/deadlines.md", "- [x] 2026-11-25 Done\n")
        chores.heartbeat(self.vault, {}, self.TODAY)
        self.assertEqual(self.sent, [])
        self.assertIn("no message", self.log())

    def test_silent_when_the_file_is_missing(self):
        self.assertEqual(chores.heartbeat(self.vault, {}, self.TODAY), 0)
        self.assertEqual(self.sent, [])

    def test_a_custom_file_and_the_european_date_format(self):
        self.write("notes/due.md", "- [ ] 25/11/2026 Call the plumber\n- [ ] 25/11/2026 Renew the pass\n")
        chores.heartbeat(self.vault, {"DEADLINES_FILE": "notes/due.md"}, self.TODAY)
        self.assertIn("these things", self.sent[0])
        self.assertIn("- Call the plumber", self.sent[0])

    def test_shows_at_most_three_and_shortens_long_lines(self):
        lines = "".join(f"- [ ] 2026-11-25 Item {n}\n" for n in range(5))
        self.write("02_ops/finance/deadlines.md", lines + "- [ ] 2026-11-25 " + "word " * 40 + "\n")
        chores.heartbeat(self.vault, {}, self.TODAY)
        self.assertEqual(self.sent[0].count("\n- "), 3)
        self.assertNotIn("Item 3", self.sent[0])
        self.assertTrue(all(len(clean) < 100 for clean in chores.due_today(
            os.path.join(self.vault, "02_ops/finance/deadlines.md"), self.TODAY)))

    def test_a_message_that_cannot_be_sent_is_an_error(self):
        self.write("02_ops/finance/deadlines.md", "- [ ] 2026-11-25 Pay\n")
        with mock.patch.object(chores, "notify", lambda env, text: False):
            self.assertEqual(chores.heartbeat(self.vault, {}, self.TODAY), 1)
        self.assertIn("NOT sent", self.log())


@unittest.skipUnless(shutil.which("git"), "needs git")
class TestLint(VaultCase):
    def run_lint(self):
        out = os.path.join(self.dir, "lint.md")
        self.assertEqual(chores.lint(self.vault, {}, out), 0)
        return open(out).read()

    def test_finds_broken_paths_links_and_orphans(self):
        self.write("CLAUDE.md", "See `01_wiki/home.md` and `01_wiki/gone.md`.\n")
        self.write("01_wiki/home.md", "[ok](other.md) [bad](missing.md)\n")
        self.write("01_wiki/other.md", "other\n")
        self.write("01_wiki/lonely.md", "nobody names me\n")
        report = self.run_lint()
        self.assertIn("`01_wiki/gone.md`", report)
        self.assertIn("(missing.md)", report)
        self.assertNotIn("(other.md)", report)
        self.assertIn("01_wiki/lonely.md", report)
        self.assertNotIn("- 01_wiki/other.md", report)

    def test_a_clean_vault_reports_none(self):
        self.write("CLAUDE.md", "`01_wiki/home.md`\n")
        self.write("01_wiki/home.md", "hi\n")
        report = self.run_lint()
        self.assertIn("Broken links: 0. Orphans: 0.", report)

    def test_local_and_archive_notes_are_ignored(self):
        self.write("CLAUDE.md", "nothing\n")
        self.write("01_wiki/secret.local.md", "private\n")
        self.write("05_archive/old.md", "old\n")
        self.assertIn("Files checked: 0", self.run_lint())

    def test_the_report_goes_to_the_agent_folder_by_default(self):
        self.write("CLAUDE.md", "x\n")
        chores.lint(self.vault, {})
        self.assertTrue(os.path.exists(os.path.join(self.vault, ".agent", "lint.md")))

    def test_the_example_vault_has_no_broken_links(self):
        copy = os.path.join(self.dir, "example")
        shutil.copytree(os.path.join(ROOT, "vault"), copy)
        out = os.path.join(self.dir, "lint.md")
        chores.lint(copy, {}, out)
        self.assertIn("Broken links: 0", open(out).read())


class TestCommandLine(unittest.TestCase):
    def test_unknown_command_prints_usage(self):
        self.assertEqual(chores.main(["nope"]), 2)
        self.assertEqual(chores.main([]), 2)

    def test_notify_without_a_token_does_nothing(self):
        self.assertFalse(chores.notify({}, "hi"))


class TestPlistTemplate(unittest.TestCase):
    TEMPLATE = os.path.join(ROOT, "automations", "launchd", "chores.plist.template")

    def test_runs_the_chosen_command_at_the_chosen_time(self):
        out = tempfile.NamedTemporaryFile(suffix=".plist", delete=False)
        out.close()
        self.addCleanup(os.remove, out.name)
        helper.fill_plist(self.TEMPLATE, out.name, ["LABEL=local.test.autosave", "REPO=/tmp/repo",
                                                    "PATH=/usr/bin", "LOGDIR=/tmp/logs", "COMMAND=autosave",
                                                    "HOUR=23", "MINUTE=30"])
        data = plistlib.load(open(out.name, "rb"))
        self.assertEqual(data["ProgramArguments"][-2:], ["/tmp/repo/automations/chores.py", "autosave"])
        self.assertEqual(data["StartCalendarInterval"], {"Hour": 23, "Minute": 30})
        self.assertEqual(data["Umask"], 63)

    def test_installer_sets_up_every_chore(self):
        import service
        jobs = {j.name: j for j in service.owner_jobs()}
        for chore, at in (("autosave", (None, 23, 30)), ("backup", (None, 23, 45)), ("heartbeat", (None, 19, 0))):
            self.assertEqual((jobs[chore].at, jobs[chore].args, jobs[chore].template), (at, (chore,), "chores"))


if __name__ == "__main__":
    unittest.main()
