"""Tests for bot/memory.py and automations/night.py. Standard library only, no network, no real claude.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import importlib.util
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from datetime import date, datetime
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


memory = load("agent_memory", "bot/memory.py")
night = load("agent_night", "automations/night.py")

DIARY = """# Diary

## Months
### 2026-09
September was the month of the new boiler.

## Weeks
### Week 2026-10-26 / 2026-11-01
A quiet week, mostly about the car.

## Days
### 2026-10-20 (Tuesday)
An old day that is out of the window.
### 2026-11-10 (Tuesday)
Alex asked about the insurance renewal.
### 2026-11-11 (Wednesday)
We booked the car service.
"""


class VaultCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = os.path.join(self.tmp.name, "vault")
        self.state = memory.state_dir(self.vault)
        os.makedirs(self.state)

    def write(self, rel, text):
        path = os.path.join(self.vault, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path


class TestContext(VaultCase):
    def test_empty_vault_gives_no_context(self):
        self.assertEqual(memory.context(self.state), "")

    def test_diary_keeps_summaries_and_the_last_week_only(self):
        text = memory.diary_text(self.write(".agent/telegram/diary.md", DIARY), today=date(2026, 11, 12))
        self.assertIn("new boiler", text)
        self.assertIn("quiet week", text)
        self.assertIn("insurance renewal", text)
        self.assertIn("car service", text)
        self.assertNotIn("out of the window", text)

    def test_long_diary_is_cut_at_the_limit_and_keeps_the_newest_days(self):
        days = "".join(f"### 2026-11-{d:02d} (x)\n{'word ' * 400}\nmarker-{d}\n" for d in range(5, 12))
        self.write(".agent/telegram/diary.md", "## Days\n" + days)
        text = memory.diary_text(os.path.join(self.state, "diary.md"), today=date(2026, 11, 12))
        self.assertLessEqual(len(text), memory.DIARY_CHARS)
        self.assertIn("marker-11", text)

    def test_context_has_diary_thread_and_only_open_commitments(self):
        self.write(".agent/telegram/diary.md", DIARY)
        self.write(".agent/telegram/thread.md", "insurance quotes\nwaiting for the broker\n")
        self.write(".agent/telegram/commitments.md",
                   "- 2026-11-20 | send the quote summary | open\n- 2026-11-18 | call the plumber | done\n")
        out = memory.context(self.state, today=date(2026, 11, 12))
        self.assertIn("waiting for the broker", out)
        self.assertIn("send the quote summary", out)
        self.assertNotIn("call the plumber", out)

    def test_late_commitments_are_shown_until_they_are_too_old(self):
        self.write(".agent/telegram/commitments.md",
                   "- 2026-11-10 | call the garage | open (late)\n- 2026-11-09 | send the photo (late) | open\n"
                   "- 2026-10-02 | an old promise (late) | open\n- 2026-11-11 | not needed | dropped\n")
        out = memory.context(self.state, today=date(2026, 11, 12))
        self.assertIn("call the garage", out)
        self.assertIn("send the photo", out)
        self.assertNotIn("an old promise", out)
        self.assertNotIn("not needed", out)

    def test_with_many_commitments_the_nearest_are_shown(self):
        days = [f"- 2026-12-{d:02d} | promise {d} | open" for d in range(1, 21)]
        self.write(".agent/telegram/commitments.md",
                   "\n".join(["- 2026-11-11 | late one | open (late)", *days, "- call the aunt | open"]) + "\n")
        out = memory.context(self.state, today=date(2026, 11, 12))
        shown = [l for l in out.splitlines() if l.startswith("- ")]
        self.assertEqual(len(shown), memory.MAX_COMMITMENTS)
        self.assertIn("late one", shown[0])
        self.assertIn("promise 14 ", shown[-1])
        self.assertIn("(7 more", out)

    def test_save_thread_rewrites_the_whole_file(self):
        memory.save_thread(self.state, "car service | waiting for the garage | calm")
        memory.save_thread(self.state, "holiday | choosing dates")
        text = open(os.path.join(self.state, "thread.md")).read()
        self.assertEqual(text, "holiday\nchoosing dates\n")

    def test_empty_thread_is_ignored(self):
        memory.save_thread(self.state, "topic")
        memory.save_thread(self.state, " | ")
        self.assertEqual(open(os.path.join(self.state, "thread.md")).read(), "topic\n")


class TestRecall(VaultCase):
    def chat(self, *pairs):
        with open(os.path.join(self.state, "chat.jsonl"), "a") as f:
            for user, claude in pairs:
                f.write(json.dumps({"t": time.time(), "ts": "2026-11-12 10:00", "user": user, "claude": claude}) + "\n")

    def test_finds_chat_notes_and_diary(self):
        self.chat(("what did the plumber say", "He comes on Friday for the boiler."))
        self.write("01_wiki/car.md", "# Car\n\n## Service\nService done on 2026-10-02 at Rossi garage.\n")
        self.write(".agent/telegram/diary.md", DIARY)
        memory.index(self.vault)
        self.assertTrue(any("chat" == s for _, s, _ in memory.search(self.vault, "plumber boiler")))
        rows = memory.search(self.vault, "garage")
        self.assertEqual([s for _, s, _ in rows], [os.path.join("01_wiki", "car.md")])
        self.assertEqual(rows[0][0], "2026-10-02")
        self.assertTrue(any(s.endswith("diary.md") for _, s, _ in memory.search(self.vault, "insurance")))

    def test_private_and_runtime_files_are_not_indexed(self):
        self.write("01_wiki/secret.local.md", "## Bank\nneverindexedword")
        self.write("05_archive/old.md", "## Old\nneverindexedword")
        self.write(".agent/memory.md", "neverindexedword")
        self.write("00_inbox/telegram/note.md", "neverindexedword")
        self.write("01_wiki/ok.md", "## Ok\nindexedok")
        memory.index(self.vault)
        self.assertEqual(memory.search(self.vault, "neverindexedword"), [])
        self.assertEqual(len(memory.search(self.vault, "indexedok")), 1)

    def test_second_run_only_adds_what_is_new(self):
        self.chat(("one", "first reply"))
        self.write("01_wiki/a.md", "## A\nalpha")
        added, _ = memory.index(self.vault)
        self.assertGreater(added, 0)
        self.assertEqual(memory.index(self.vault)[0], 0)
        self.chat(("two", "second reply"))
        self.assertEqual(memory.index(self.vault)[0], 1)

    def test_changed_and_deleted_notes_are_updated(self):
        path = self.write("01_wiki/a.md", "## A\nalphaold")
        memory.index(self.vault)
        with open(path, "w") as f:
            f.write("## A\nalphanew")
        os.utime(path, (time.time() + 5, time.time() + 5))
        memory.index(self.vault)
        self.assertEqual(memory.search(self.vault, "alphaold"), [])
        self.assertEqual(len(memory.search(self.vault, "alphanew")), 1)
        os.remove(path)
        memory.index(self.vault)
        self.assertEqual(memory.search(self.vault, "alphanew"), [])

    def test_any_word_matches_when_all_words_do_not(self):
        self.write("01_wiki/a.md", "## A\nthe boiler is old")
        memory.index(self.vault)
        self.assertEqual(len(memory.search(self.vault, "boiler warranty")), 1)

    def test_prefix_phrase_and_odd_characters_do_not_crash(self):
        self.write("01_wiki/a.md", "## A\ninsurance renewal in March")
        memory.index(self.vault)
        self.assertEqual(len(memory.search(self.vault, "insur*")), 1)
        self.assertEqual(len(memory.search(self.vault, '"renewal in March"')), 1)
        self.assertEqual(memory.search(self.vault, "') OR ( --"), [])
        self.assertEqual(memory.search(self.vault, ""), [])

    def test_search_builds_the_index_when_it_does_not_exist(self):
        self.write("01_wiki/a.md", "## A\nuniquewordshere")
        self.assertEqual(len(memory.search(self.vault, "uniquewordshere")), 1)

    def test_command_line(self):
        self.write("01_wiki/a.md", "## A\ncommandlinecheck")
        with mock.patch.dict(os.environ, {"VAULT_DIR": self.vault}), mock.patch("builtins.print") as out:
            self.assertEqual(memory.main(["index"]), 0)
            self.assertEqual(memory.main(["search", "commandlinecheck"]), 0)
            self.assertEqual(memory.main(["search", "zzzznothing"]), 0)
            self.assertEqual(memory.main([]), 2)
        printed = "\n".join(str(c.args[0]) for c in out.call_args_list)
        self.assertIn("a.md", printed)
        self.assertIn("Nothing found.", printed)


class TestNight(VaultCase):
    def setUp(self):
        super().setUp()
        self.fake = os.path.join(self.tmp.name, "claude")
        with open(self.fake, "w") as f:
            f.write(f"#!/bin/sh\nexec {sys.executable} -I {HERE}/fake_claude.py \"$@\"\n")
        os.chmod(self.fake, os.stat(self.fake).st_mode | stat.S_IXUSR)
        self.calls = os.path.join(self.tmp.name, "calls.jsonl")
        patcher = mock.patch.dict(os.environ, {"FAKE_CLAUDE_LOG": self.calls, "FAKE_CLAUDE_REPLY": "2 facts filed"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.write(".agent/prompts/night.md", "# Nightly tidy-up\nsteps")

    def calls_made(self):
        try:
            return [json.loads(line) for line in open(self.calls)]
        except OSError:
            return []

    def chat_line(self, user, claude, t=None):
        with open(os.path.join(self.state, "chat.jsonl"), "a") as f:
            f.write(json.dumps({"t": t or time.time(), "ts": "2026-11-12 18:00", "user": user, "claude": claude}) + "\n")

    def log(self):
        return open(os.path.join(self.state, "night.log")).read()

    def test_no_new_exchanges_means_no_model_call(self):
        self.assertEqual(night.run(self.vault, self.fake, "sonnet"), 0)
        self.assertEqual(self.calls_made(), [])
        self.assertIn("no new exchanges", self.log())

    def test_new_exchanges_start_one_session_with_the_chat_in_the_prompt(self):
        self.chat_line("I paid the condo fee", "Noted, 317 euros")
        self.assertEqual(night.run(self.vault, self.fake, "sonnet"), 0)
        (call,) = self.calls_made()
        args = call["args"]
        prompt = args[args.index("-p") + 1]
        self.assertIn("I paid the condo fee", prompt)
        self.assertIn("# Nightly tidy-up", prompt)
        self.assertEqual(args[args.index("--model") + 1], "sonnet")
        tools = args[args.index("--allowedTools") + 1:args.index("--settings")]
        self.assertEqual(tools, ["Read", "Edit", "Write", "Glob", "Grep"])
        self.assertIn("guard.py", args[args.index("--settings") + 1])
        self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(self.vault))
        self.assertIn("2 facts filed", self.log())

    def test_the_tidy_up_knows_the_persons_language(self):
        self.chat_line("ho pagato il condominio", "Segnato")
        night.run(self.vault, self.fake, "sonnet", language="it")
        args = self.calls_made()[0]["args"]
        self.assertIn("The person's language is Italian", args[args.index("-p") + 1])

    def test_a_second_run_does_not_repeat_the_same_exchanges(self):
        self.chat_line("first", "reply")
        night.run(self.vault, self.fake, "sonnet", now=time.time())
        night.run(self.vault, self.fake, "sonnet", now=time.time() + 60)
        self.assertEqual(len(self.calls_made()), 1)

    def test_failed_run_keeps_the_exchanges_for_the_next_night(self):
        self.chat_line("important", "reply")
        broken = os.path.join(self.tmp.name, "broken")
        with open(broken, "w") as f:
            f.write("#!/bin/sh\necho not json\nexit 3\n")
        os.chmod(broken, 0o755)
        self.assertEqual(night.run(self.vault, broken, "sonnet"), 1)
        self.assertIn("error", self.log())
        self.assertEqual(night.run(self.vault, self.fake, "sonnet"), 0)
        self.assertEqual(len(self.calls_made()), 1)

    def test_missing_prompt_is_reported(self):
        os.remove(os.path.join(self.vault, ".agent", "prompts", "night.md"))
        self.chat_line("hello", "hi")
        self.assertEqual(night.run(self.vault, self.fake, "sonnet"), 1)
        self.assertIn("night.md", self.log())

    def test_an_error_told_by_claude_is_not_a_tidy_up(self):
        # claude can answer with an error and exit code 0: the exchanges must stay for the next night
        self.write(".agent/telegram/chat.jsonl", json.dumps({"t": time.time(), "ts": "x", "user": "a", "claude": "b"}) + "\n")
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_ERROR": "1", "FAKE_CLAUDE_REPLY": "Please run /login"}):
            self.assertEqual(night.run(self.vault, self.fake, "sonnet"), 1)
        self.assertFalse(os.path.exists(os.path.join(self.state, "night_last")))
        self.assertIn("Please run /login", open(os.path.join(self.state, "night.log")).read())

    def test_night_run_also_indexes_the_vault(self):
        self.write("01_wiki/a.md", "## A\nindexedbynight")
        night.run(self.vault, self.fake, "sonnet")
        self.assertEqual(len(memory.search(self.vault, "indexedbynight")), 1)

    def test_only_long_chats_are_cut_and_the_newest_part_is_kept(self):
        for i in range(30):
            self.chat_line(f"message {i} " + "x" * 5000, "ok")
        text = night.exchanges(os.path.join(self.state, "chat.jsonl"), 0)
        self.assertLessEqual(len(text), night.MAX_CHAT)
        self.assertIn("message 29", text)

    def test_vault_must_be_configured(self):
        with mock.patch.dict(os.environ, {"VAULT_DIR": ""}), mock.patch("sys.stderr"):
            self.assertEqual(night.main(), 1)


if __name__ == "__main__":
    unittest.main()
