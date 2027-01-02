"""Tests for the character: automations/reflect.py, automations/review.py, the notebook in bot/memory.py and the
dream and month flags of automations/night.py. Standard library only, no network, no real claude.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import importlib.util
import json
import os
import plistlib
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


memory = load("agent_memory_c", "bot/memory.py")
night = load("agent_night_c", "automations/night.py")
reflect = load("agent_reflect_c", "automations/reflect.py")
review = load("agent_review_c", "automations/review.py")
sys.path.insert(0, os.path.join(ROOT, "hooks"))
import guard as hook  # noqa: E402

# 2026-11-28 is a Saturday, 2026-11-30 a Monday
SATURDAY_EVENING = time.mktime(datetime(2026, 11, 28, 20, 0).timetuple())
MONDAY_WORK = time.mktime(datetime(2026, 11, 30, 11, 0).timetuple())
ENV = {"TELEGRAM_BOT_TOKEN": "1:x", "TELEGRAM_CHAT_ID": "42"}


class FakeClaudeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = os.path.join(self.tmp.name, "vault")
        self.state = os.path.join(self.vault, ".agent", "telegram")
        os.makedirs(self.state)
        self.fake = os.path.join(self.tmp.name, "claude")
        with open(self.fake, "w") as f:
            f.write(f"#!/bin/sh\nexec {sys.executable} -I {HERE}/fake_claude.py \"$@\"\n")
        os.chmod(self.fake, os.stat(self.fake).st_mode | stat.S_IXUSR)
        self.calls = os.path.join(self.tmp.name, "calls.jsonl")
        self.reply("I keep thinking about the boiler quote.")

    def reply(self, text):
        patcher = mock.patch.dict(os.environ, {"FAKE_CLAUDE_LOG": self.calls, "FAKE_CLAUDE_REPLY": text})
        patcher.start()
        self.addCleanup(patcher.stop)

    def calls_made(self):
        try:
            return [json.loads(line) for line in open(self.calls)]
        except OSError:
            return []

    def prompt(self, i=-1):
        args = self.calls_made()[i]["args"]
        return args[args.index("-p") + 1]

    def write(self, rel, text):
        path = os.path.join(self.vault, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def chat_line(self, user, claude, t):
        with open(os.path.join(self.state, "chat.jsonl"), "a") as f:
            f.write(json.dumps({"t": t, "ts": "2026-11-28 19:00", "user": user, "claude": claude}) + "\n")

    def usage(self, level, session, t):
        with open(os.path.join(self.state, "usage.json"), "w") as f:
            json.dump({"t": t, "read": "2026-11-28 19:30", "level": level, "session_pct": session,
                       "week_pct": 20}, f)


class TestReflect(FakeClaudeCase):
    def setUp(self):
        super().setUp()
        self.write("soul.md", "# Juno\nCalm, a bit dry.")
        self.notebook = os.path.join(self.state, "notebook.md")
        self.send = mock.patch.object(reflect, "send_message", return_value=True)
        self.sent = self.send.start()
        self.addCleanup(self.send.stop)

    def run_at(self, t, env=None, **kw):
        return reflect.run(self.vault, self.fake, "sonnet", dict(env if env is not None else ENV), now=t, **kw)

    def test_writes_an_entry_with_no_tools_and_the_soul_in_the_prompt(self):
        self.chat_line("the plumber sent the quote", "Saved it", SATURDAY_EVENING - 600)
        self.assertEqual(self.run_at(SATURDAY_EVENING), 0)
        (call,) = self.calls_made()
        args = call["args"]
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertNotIn("--allowedTools", args)
        self.assertEqual(args[args.index("--model") + 1], "sonnet")
        self.assertIn("Calm, a bit dry.", self.prompt())
        self.assertIn("the plumber sent the quote", self.prompt())
        text = open(self.notebook).read()
        self.assertIn("### 2026-11-28 20:00\nI keep thinking about the boiler quote.", text)

    def test_idle_with_a_recent_entry_makes_no_call(self):
        self.write(".agent/telegram/notebook.md", "# Notebook\n\n### 2026-11-28 19:00\nold thought\n")
        os.utime(self.notebook, (SATURDAY_EVENING - 3600, SATURDAY_EVENING - 3600))
        self.assertEqual(self.run_at(SATURDAY_EVENING), 0)
        self.assertEqual(self.calls_made(), [])

    def test_idle_for_more_than_three_hours_thinks_again(self):
        self.write(".agent/telegram/notebook.md", "# Notebook\n\n### 2026-11-28 15:00\nold thought\n")
        os.utime(self.notebook, (SATURDAY_EVENING - 4 * 3600, SATURDAY_EVENING - 4 * 3600))
        self.run_at(SATURDAY_EVENING)
        self.assertEqual(len(self.calls_made()), 1)
        self.assertIn("old thought", self.prompt())

    def test_tight_or_critical_usage_skips(self):
        self.chat_line("hello", "hi", SATURDAY_EVENING - 60)
        for level, session in (("critical", 10), ("watch", 10), ("ok", 61)):
            self.usage(level, session, SATURDAY_EVENING - 60)
            self.assertEqual(self.run_at(SATURDAY_EVENING), 0)
        self.assertEqual(self.calls_made(), [])
        self.assertIn("skipped", open(os.path.join(self.state, "reflect.log")).read())
        self.usage("ok", 40, SATURDAY_EVENING - 60)
        self.run_at(SATURDAY_EVENING)
        self.assertEqual(len(self.calls_made()), 1)

    def test_off_and_outside_the_hours_make_no_call(self):
        self.chat_line("hello", "hi", SATURDAY_EVENING - 60)
        self.run_at(SATURDAY_EVENING, dict(ENV, REFLECT="off"))
        self.run_at(SATURDAY_EVENING, dict(ENV, REFLECT_HOURS="8-19"))
        self.run_at(time.mktime(datetime(2026, 11, 28, 3, 0).timetuple()))
        self.assertEqual(self.calls_made(), [])

    def test_nothing_writes_no_entry_but_counts_as_a_thought(self):
        self.reply("NOTHING")
        self.chat_line("ok", "ok", SATURDAY_EVENING - 60)
        self.run_at(SATURDAY_EVENING)
        self.assertEqual(reflect.entries(open(self.notebook).read()), [])
        self.run_at(SATURDAY_EVENING + 3600)  # nothing new since the touch: no second call
        self.assertEqual(len(self.calls_made()), 1)

    def test_todo_lines_go_to_the_commitments(self):
        self.reply("A quiet day.\nTODO: ask Alex about the dentist booking")
        self.chat_line("hi", "hi", SATURDAY_EVENING - 60)
        self.run_at(SATURDAY_EVENING)
        commitments = open(os.path.join(self.state, "commitments.md")).read()
        self.assertEqual(commitments, "- 2026-11-28 | ask Alex about the dentist booking (from the notebook) | open\n")
        self.assertNotIn("TODO", open(self.notebook).read())
        self.assertIn("ask Alex about the dentist booking", memory.context(self.state, today=datetime(2026, 11, 28).date()))

    def test_tell_is_sent_once_a_day_and_added_to_the_chat(self):
        self.reply("I liked today.\nTELL: Good luck with the boiler tomorrow, I am curious how it goes.")
        self.chat_line("hi", "hi", SATURDAY_EVENING - 60)
        self.run_at(SATURDAY_EVENING)
        self.sent.assert_called_once()
        self.assertIn("Good luck with the boiler", self.sent.call_args[0][1])
        last = json.loads(open(os.path.join(self.state, "chat.jsonl")).read().splitlines()[-1])
        self.assertEqual(last["user"], reflect.TELL_MARK)
        self.assertNotIn("TELL", open(self.notebook).read())
        self.assertIn("I liked today.", open(self.notebook).read())
        # the told thought is not a new exchange, and a second TELL the same day is not sent nor asked for
        self.chat_line("thanks", "you are welcome", SATURDAY_EVENING + 1800)
        self.run_at(SATURDAY_EVENING + 3600)
        self.assertEqual(self.sent.call_count, 1)
        self.assertNotIn("TELL:", self.prompt())
        self.assertIn("TELL:", self.prompt(0))

    def test_tell_is_never_sent_in_work_hours_or_when_off(self):
        self.reply("Thinking.\nTELL: hello")
        self.chat_line("hi", "hi", SATURDAY_EVENING - 60)
        self.run_at(SATURDAY_EVENING, dict(ENV, REFLECT_TELL="off"))
        self.assertNotIn("TELL:", self.prompt())
        self.chat_line("hi", "hi", SATURDAY_EVENING + 3000)
        self.run_at(SATURDAY_EVENING + 3600, dict(ENV, REFLECT_WORK_HOURS="1-7 0-24"))
        self.assertNotIn("TELL:", self.prompt())
        self.chat_line("hi", "hi", MONDAY_WORK - 60)
        self.run_at(MONDAY_WORK)
        self.assertNotIn("TELL:", self.prompt())
        self.assertEqual(len(self.calls_made()), 3)
        self.sent.assert_not_called()

    def test_work_hours_and_hour_range_parsing(self):
        self.assertTrue(reflect.in_work_hours("1-5 9-18", datetime(2026, 11, 30, 9, 0)))
        self.assertFalse(reflect.in_work_hours("1-5 9-18", datetime(2026, 11, 30, 18, 0)))
        self.assertFalse(reflect.in_work_hours("1-5 9-18", datetime(2026, 11, 28, 11, 0)))
        self.assertFalse(reflect.in_work_hours("", datetime(2026, 11, 30, 11, 0)))
        self.assertEqual(reflect.hour_range("7-22"), (7, 22))
        self.assertEqual(reflect.hour_range("nonsense"), (8, 23))

    def test_notebook_keeps_the_last_sixty_entries(self):
        old = "".join(f"### 2026-10-{1 + i // 24:02d} {i % 24:02d}:00\nthought {i}\n\n" for i in range(70))
        self.write(".agent/telegram/notebook.md", "# Notebook\n\n" + old)
        self.chat_line("hi", "hi", time.time() + 10)
        self.run_at(SATURDAY_EVENING)
        kept = reflect.entries(open(self.notebook).read())
        self.assertEqual(len(kept), reflect.KEEP)
        self.assertIn("thought 69", kept[-2])
        self.assertNotIn("thought 10\n", open(self.notebook).read())

    def test_profile_uses_its_own_folder_and_the_shared_limits(self):
        home = os.path.join(self.vault, ".agent", "profiles", "ana")
        os.makedirs(os.path.join(home, ".agent", "telegram"))
        with open(os.path.join(home, "soul.md"), "w") as f:
            f.write("Assistant of ana, playful.")
        with open(os.path.join(home, ".agent", "telegram", "chat.jsonl"), "w") as f:
            f.write(json.dumps({"t": SATURDAY_EVENING - 60, "ts": "x", "user": "hi", "claude": "hi"}) + "\n")
        self.usage("critical", 10, SATURDAY_EVENING - 60)  # the owner's limits stop the profile too
        reflect.run(home, self.fake, "sonnet", dict(ENV), now=SATURDAY_EVENING, profile="ana", shared=self.vault)
        self.assertEqual(self.calls_made(), [])
        self.usage("ok", 10, SATURDAY_EVENING - 60)
        reflect.run(home, self.fake, "sonnet", dict(ENV), now=SATURDAY_EVENING, profile="ana", shared=self.vault)
        (call,) = self.calls_made()
        self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(home))
        self.assertIn("playful", self.prompt())
        self.assertNotIn("Calm, a bit dry", self.prompt())
        self.assertIn("claudeMdExcludes", call["args"][call["args"].index("--settings") + 1])
        self.assertTrue(os.path.exists(os.path.join(home, ".agent", "telegram", "notebook.md")))
        self.assertFalse(os.path.exists(self.notebook))
        ledger = open(os.path.join(self.state, "ledger.jsonl")).read()
        self.assertIn("ana", ledger)

    def test_an_error_told_by_claude_is_not_a_thought(self):
        self.chat_line("hi", "hi", SATURDAY_EVENING - 60)
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_ERROR": "1", "FAKE_CLAUDE_REPLY": "Please run /login"}):
            self.assertEqual(self.run_at(SATURDAY_EVENING), 1)
        self.assertFalse(os.path.exists(self.notebook))

        broken = os.path.join(self.tmp.name, "broken")
        with open(broken, "w") as f:
            f.write("#!/bin/sh\necho not json\nexit 3\n")
        os.chmod(broken, 0o755)
        self.chat_line("hi", "hi", SATURDAY_EVENING - 60)
        self.assertEqual(reflect.run(self.vault, broken, "sonnet", dict(ENV), now=SATURDAY_EVENING), 1)
        self.assertIn("error", open(os.path.join(self.state, "reflect.log")).read())
        self.assertFalse(os.path.exists(self.notebook))


class TestNotebookInContext(FakeClaudeCase):
    def test_context_has_the_last_three_entries_capped(self):
        body = "".join(f"### 2026-11-2{i} 10:00\nthought number {i}\n\n" for i in range(5))
        self.write(".agent/telegram/notebook.md", "# Notebook\n\n" + body)
        ctx = memory.context(self.state)
        self.assertIn("Your own recent thoughts", ctx)
        self.assertIn("thought number 4", ctx)
        self.assertIn("thought number 2", ctx)
        self.assertNotIn("thought number 1", ctx)
        self.write(".agent/telegram/notebook.md", "### 2026-11-28 10:00\n" + "x" * 5000)
        self.assertLessEqual(len(memory.notebook_text(os.path.join(self.state, "notebook.md"))),
                             memory.NOTEBOOK_CHARS)

    def test_no_notebook_no_section(self):
        self.assertNotIn("recent thoughts", memory.context(self.state))


class TestNightFlags(FakeClaudeCase):
    def test_dream_and_last_day_are_decided_in_code(self):
        flags = night.night_flags
        self.assertEqual(flags(datetime(2026, 11, 25)), {"dream": True, "last_day": False, "sunday": False})
        self.assertEqual(flags(datetime(2026, 11, 28))["dream"], True)
        self.assertEqual(flags(datetime(2026, 11, 29)), {"dream": False, "last_day": False, "sunday": True})
        self.assertEqual(flags(datetime(2026, 11, 30))["last_day"], True)
        self.assertEqual(flags(datetime(2028, 2, 28))["last_day"], False)
        self.assertEqual(flags(datetime(2028, 2, 29))["last_day"], True)
        self.assertEqual(flags(datetime(2026, 11, 25), "")["dream"], False)
        self.assertEqual(flags(datetime(2026, 11, 30), "1")["dream"], True)

    def test_flags_reach_the_prompt(self):
        self.write(".agent/prompts/night.md", "# Nightly tidy-up")
        self.chat_line("hi", "hi", SATURDAY_EVENING - 60)
        night.run(self.vault, self.fake, "sonnet", now=SATURDAY_EVENING + 3 * 3600 - 60)
        self.assertIn("Sunday: no. Last day of the month: no. Dream night: yes.", self.prompt())

    def test_a_quiet_dream_night_runs_only_with_a_diary(self):
        self.write(".agent/prompts/night.md", "# Nightly tidy-up")
        night.run(self.vault, self.fake, "sonnet", now=SATURDAY_EVENING, dream_days="6")
        self.assertEqual(self.calls_made(), [])
        self.write(".agent/telegram/diary.md", "# Diary\n\n## Days\n### 2026-11-20 (Friday)\nA day.")
        night.run(self.vault, self.fake, "sonnet", now=SATURDAY_EVENING + 60, dream_days="6")
        self.assertIn("(none today)", self.prompt())
        night.run(self.vault, self.fake, "sonnet", now=SATURDAY_EVENING + 120, dream_days="")
        self.assertEqual(len(self.calls_made()), 1)

    def test_prompt_has_the_dream_month_and_friction_steps(self):
        text = open(os.path.join(ROOT, "vault", ".agent", "prompts", "night.md")).read()
        for words in ("night, dream", "the last day of the month is yes", "## Months", ".agent/friction.md"):
            self.assertIn(words, text)

    def test_month_summary_heading_is_read_back_as_a_month(self):
        self.write(".agent/telegram/diary.md", "# Diary\n\n## Months\n### 2026-10 (October)\nThe month of the car.\n")
        self.assertIn("The month of the car", memory.context(self.state))


class TestReview(FakeClaudeCase):
    def setUp(self):
        super().setUp()
        self.write(".agent/prompts/review.md", "# Weekly self-review\nsteps")
        self.send = mock.patch.object(review, "send_message", return_value=True)
        self.sent = self.send.start()
        self.addCleanup(self.send.stop)

    def test_critical_usage_or_off_skips(self):
        self.usage("critical", 10, MONDAY_WORK - 60)
        self.assertEqual(review.run(self.vault, self.fake, "sonnet", dict(ENV), now=MONDAY_WORK), 0)
        self.usage("ok", 10, MONDAY_WORK - 60)
        review.run(self.vault, self.fake, "sonnet", dict(ENV, REVIEW="off"), now=MONDAY_WORK)
        self.assertEqual(self.calls_made(), [])
        self.assertIn("critical", open(os.path.join(self.state, "review.log")).read())

    def test_builds_the_prompt_runs_under_the_guard_and_sends_the_summary(self):
        self.chat_line("no, I told you already", "sorry", MONDAY_WORK - 86400)
        self.chat_line("very old", "x", MONDAY_WORK - 10 * 86400)
        with open(os.path.join(self.state, "errors.log"), "w") as f:
            f.write("2026-11-29 10:00 | attachment: timeout\n2026-11-01 10:00 | ancient error\n")
        summary = self.write(".agent/review_last.md", "old")
        os.utime(summary, (MONDAY_WORK - 86400 * 7, MONDAY_WORK - 86400 * 7))
        fake_summary = "Self-review 2026-11-30\nFixed the morning message.\n#3 a reminder for the car (time, low)"
        real_run = subprocess.run

        def run_and_write_summary(*a, **kw):  # stands in for the session writing review_last.md
            result = real_run(*a, **kw)
            with open(summary, "w") as f:
                f.write(fake_summary)
            return result
        with mock.patch.object(review.subprocess, "run", side_effect=run_and_write_summary):
            self.assertEqual(review.run(self.vault, self.fake, "sonnet", dict(ENV), now=MONDAY_WORK), 0)
        args = self.calls_made()[0]["args"]
        prompt = self.prompt()
        self.assertIn("# Weekly self-review", prompt)
        self.assertIn("no, I told you already", prompt)
        self.assertNotIn("very old", prompt)
        self.assertIn("attachment: timeout", prompt)
        self.assertNotIn("ancient error", prompt)
        self.assertEqual(args[args.index("--allowedTools") + 1:args.index("--settings")],
                         ["Read", "Edit", "Write", "Glob", "Grep"])
        self.assertIn("guard.py", args[args.index("--settings") + 1])
        self.sent.assert_called_once()
        self.assertEqual(self.sent.call_args[0][1], fake_summary)
        self.assertIn("Fixed the morning message", open(os.path.join(self.state, "sent.jsonl")).read())
        self.assertIn("Fixed the morning message", open(os.path.join(self.state, "chat.jsonl")).read())

    def test_no_new_summary_sends_nothing(self):
        review.run(self.vault, self.fake, "sonnet", dict(ENV), now=MONDAY_WORK)
        self.assertEqual(len(self.calls_made()), 1)
        self.sent.assert_not_called()
        self.assertIn("nothing sent", open(os.path.join(self.state, "review.log")).read())

    def test_missing_prompt_is_reported(self):
        os.remove(os.path.join(self.vault, ".agent", "prompts", "review.md"))
        self.assertEqual(review.run(self.vault, self.fake, "sonnet", dict(ENV), now=MONDAY_WORK), 1)
        self.assertEqual(self.calls_made(), [])


class TestExampleFiles(unittest.TestCase):
    def test_example_vault_has_the_character_files(self):
        agent = os.path.join(ROOT, "vault", ".agent")
        self.assertIn("| # | Idea | Value | Cost | Status |", open(os.path.join(agent, "ideas.md")).read())
        for name in ("friction.md", "lessons.md", "prompts/review.md"):
            self.assertTrue(os.path.isfile(os.path.join(agent, name)), name)
        self.assertIn("yes #N", open(os.path.join(agent, "prompts", "chat.md")).read())
        self.assertIn("## Evolution", open(os.path.join(agent, "profile_template", "soul.md")).read())


class TestLaunchAgents(unittest.TestCase):
    def fill(self, template, *extra):
        out = os.path.join(tempfile.mkdtemp(), "x.plist")
        self.addCleanup(lambda: os.path.exists(out) and os.remove(out))
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "automations", "setup_helper.py"), "plist",
                            os.path.join(ROOT, "automations", "launchd", template + ".plist.template"), out,
                            "LABEL=local.x", "REPO=/r", "PATH=/usr/bin", "LOGDIR=/l", *extra],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out, "rb") as f:
            return plistlib.load(f)

    def test_reflect_runs_every_hour_and_review_on_monday_morning(self):
        data = self.fill("reflect")
        self.assertEqual(data["ProgramArguments"][-1], "/r/automations/reflect.py")
        self.assertEqual(data["StartCalendarInterval"], {"Minute": 0})
        data = self.fill("review")
        self.assertEqual(data["ProgramArguments"][-1], "/r/automations/review.py")
        self.assertEqual(data["StartCalendarInterval"], {"Weekday": 1, "Hour": 7, "Minute": 30})
        data = self.fill("profile-reflect", "PROFILE=ana", "MINUTE=17")
        self.assertEqual(data["ProgramArguments"][-3:], ["/r/automations/reflect.py", "--profile", "ana"])
        self.assertEqual(data["StartCalendarInterval"], {"Minute": 17})
        self.assertIn("ana", data["StandardErrorPath"])

    def test_installers_handle_the_new_agents(self):
        sys.path.insert(0, os.path.join(ROOT, "automations"))
        import service
        owner = {j.name: j for j in service.owner_jobs()}
        self.assertEqual((owner["reflect"].at, owner["review"].at), ((None, None, 0), (1, 7, 30)))
        profile = {j.name: j for j in service.profile_jobs("ana")}
        self.assertEqual(profile["reflect.ana"].template, "profile-reflect")
        self.assertEqual(profile["reflect.ana"].label, "local.homebrain.reflect.ana")


class TestGuardProtectsTheScripts(unittest.TestCase):
    def test_reflect_and_review_cannot_be_edited(self):
        vault = "/tmp/vault"
        for path in ("/repo/automations/reflect.py", "/repo/automations/review.py",
                     "/u/Library/LaunchAgents/local.homebrain.reflect.plist",
                     "/u/Library/LaunchAgents/local.homebrain.review.plist",
                     "/u/Library/LaunchAgents/local.homebrain.reflect.ana.plist"):
            self.assertEqual(hook.classify("Edit", {"file_path": path}, vault)[0], "config", path)
        self.assertIsNone(hook.classify("Edit", {"file_path": vault + "/.agent/prompts/chat.md"}, vault)[0])
        self.assertIsNone(hook.classify("Edit", {"file_path": vault + "/soul.md"}, vault)[0])
        self.assertIsNone(hook.classify("Edit", {"file_path": vault + "/.agent/ideas.md"}, vault)[0])


if __name__ == "__main__":
    unittest.main()
