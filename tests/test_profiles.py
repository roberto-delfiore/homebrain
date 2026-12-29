"""Tests for family profiles (docs/profiles.md): separate folders, separate settings, shared limits.

Standard library only, no network, no real claude. The guard rules for profiles are tested in hooks/test_guard.py.
Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_bot import BotCase, OWNER, load_bot  # noqa: E402

ANA = 5151


class ProfileCase(BotCase):
    def profile_bot(self, name="ana", extra=None):
        env = {"AGENT_PROFILE": name, "TELEGRAM_BOT_TOKEN": "456:ana", "TELEGRAM_CHAT_ID": str(ANA)}
        env.update(extra or {})
        bot = load_bot(self.vault, self.fake, env)
        os.makedirs(bot.STATE, exist_ok=True)
        bot.send = lambda text, **kw: self.sent.append((text, kw))
        bot.BUBBLES = False
        return bot


class TestProfileName(unittest.TestCase):
    def test_bad_names_are_refused(self):
        for bad in ("../ana", "Ana", "a b", "1ana", "ana/x", "a" * 25, "ana.env"):
            with self.subTest(name=bad):
                with mock.patch.dict(os.environ, {"AGENT_PROFILE": bad}):
                    sys.modules.pop("telegram_listener", None)
                    with self.assertRaises(SystemExit):
                        load_bot("/tmp", "claude", {"AGENT_PROFILE": bad})

    def test_command_line_wins_over_environment(self):
        with mock.patch.object(sys, "argv", ["telegram_listener.py", "--profile", "bea"]):
            bot = load_bot("/tmp", "claude", {"AGENT_PROFILE": "ana"})
        self.assertEqual(bot.PROFILE, "bea")


class TestProfilePaths(ProfileCase):
    def test_owner_paths_are_unchanged(self):
        self.assertEqual(self.bot.PROFILE, "")
        self.assertEqual(self.bot.STATE, self.vault + "/.agent/telegram")
        self.assertEqual(self.bot.INBOX, self.vault + "/00_inbox/telegram")
        self.assertEqual(self.bot.SOUL, self.vault + "/soul.md")
        self.assertEqual(self.bot.CWD, self.vault)

    def test_profile_keeps_everything_in_its_folder(self):
        bot = self.profile_bot()
        home = self.vault + "/.agent/profiles/ana"
        self.assertEqual((bot.HOME, bot.STATE, bot.INBOX, bot.SOUL, bot.MEMORY, bot.CWD),
                         (home, home + "/.agent/telegram", home + "/00_inbox/telegram", home + "/soul.md",
                          home + "/.agent/memory.md", home))
        self.assertEqual(bot.FILLERS, "")
        # the limits are the subscription's: one set of usage files, the owner's
        self.assertEqual(bot.USAGE, self.vault + "/.agent/telegram")

    def test_profile_uses_the_shared_prompt_until_it_has_its_own(self):
        os.makedirs(self.vault + "/.agent/prompts")
        with open(self.vault + "/.agent/prompts/chat.md", "w") as f:
            f.write("shared")
        self.assertEqual(self.profile_bot().PROMPT, self.vault + "/.agent/prompts/chat.md")
        os.makedirs(self.vault + "/.agent/profiles/ana/.agent/prompts")
        with open(self.vault + "/.agent/profiles/ana/.agent/prompts/chat.md", "w") as f:
            f.write("mine")
        self.assertEqual(self.profile_bot().PROMPT, self.vault + "/.agent/profiles/ana/.agent/prompts/chat.md")

    def test_defaults_are_the_cautious_ones(self):
        # missing or unclear means the strict choice, add-profile.sh writes the friendlier values explicitly
        bot = self.profile_bot()
        self.assertEqual((bot.PROFILE_VAULT, bot.PROFILE_ACTIONS, bot.PROFILE_MCP), ("none", "deny", False))
        bot = self.profile_bot(extra={"PROFILE_VAULT": "everything", "PROFILE_ACTIONS": "whatever", "PROFILE_MCP": "yes"})
        self.assertEqual((bot.PROFILE_VAULT, bot.PROFILE_ACTIONS, bot.PROFILE_MCP), ("none", "deny", False))
        bot = self.profile_bot(extra={"PROFILE_VAULT": "read", "PROFILE_ACTIONS": "ask", "PROFILE_MCP": "1"})
        self.assertEqual((bot.PROFILE_VAULT, bot.PROFILE_ACTIONS, bot.PROFILE_MCP), ("read", "ask", True))


class TestProfileEnvFile(unittest.TestCase):
    def test_owner_token_never_leaks_into_a_profile(self):
        with tempfile.TemporaryDirectory() as repo:
            with open(repo + "/.env", "w") as f:
                f.write("TELEGRAM_BOT_TOKEN=owner:token\nTELEGRAM_CHAT_ID=111\nVAULT_DIR=/tmp/v\nBUBBLES=0\nASSISTANT_NAME=Juno\n")
            bot = load_bot("/tmp", "claude", {"AGENT_PROFILE": "ana"})
            with mock.patch.object(bot, "ENV_DIR", repo), mock.patch.dict(os.environ, {}, clear=False):
                for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
                    os.environ.pop(k, None)
                env = bot.load_env()  # no .env.ana yet
                self.assertNotIn("TELEGRAM_BOT_TOKEN", env)
                self.assertNotIn("TELEGRAM_CHAT_ID", env)
                self.assertNotIn("ASSISTANT_NAME", env)  # the profile's assistant chooses its own name
                self.assertEqual(env["VAULT_DIR"], "/tmp/v")  # the shared settings still come from .env
                with open(repo + "/.env.ana", "w") as f:
                    f.write("TELEGRAM_BOT_TOKEN=ana:token\nTELEGRAM_CHAT_ID=222\nPROFILE_VAULT=none\nTTS_VOICE=Ana\n")
                env = bot.load_env()
                self.assertEqual((env["TELEGRAM_BOT_TOKEN"], env["TELEGRAM_CHAT_ID"]), ("ana:token", "222"))
                self.assertEqual((env["PROFILE_VAULT"], env["TTS_VOICE"], env["BUBBLES"]), ("none", "Ana", "0"))


class TestProfileRuns(ProfileCase):
    def last_call(self):
        return self.fake_calls()[-1]

    def allowed_tools(self, call):
        args = call["args"]
        start = args.index("--allowedTools") + 1
        return args[start:args.index("--disallowedTools")]

    def test_browser_and_own_servers_without_the_owners_accounts(self):
        conf = self.vault + "/../mcp.json"
        with open(conf, "w") as f:
            json.dump({"mcpServers": {"gmail_ana": {}, "claude_ai_Gmail": {}, "bad name": {}}}, f)
        self.addCleanup(os.remove, conf)
        bot = self.profile_bot(extra={"BROWSER": "1", "PROFILE_BROWSER": "1", "PROFILE_MCP_CONFIG": conf})
        bot.ask_claude("hello")
        call = self.last_call()
        mcp = [t for t in self.allowed_tools(call) if t.startswith("mcp__")]
        self.assertEqual(sorted(mcp), ["mcp__claude-in-chrome", "mcp__gmail_ana"])
        for a in ("--chrome", "--strict-mcp-config", "--mcp-config"):
            self.assertIn(a, call["args"])
        self.assertEqual(call["profile_env"]["AGENT_PROFILE_SERVERS"], "gmail_ana")
        self.assertEqual(call["profile_env"]["AGENT_PROFILE_BROWSER"], "1")
        self.assertEqual(call["profile_env"]["AGENT_PROFILE_MCP"], "0")

    def test_the_owners_notes_are_not_loaded_into_a_profile(self):
        bot = self.profile_bot(extra={"PROFILE_VAULT": "read"})
        for background in (False, True):
            bot.ask_claude("hello", background=background)
            args = self.last_call()["args"]
            settings = json.loads(args[args.index("--settings") + 1])
            self.assertIn(self.vault.replace("\\", "/") + "/CLAUDE.md", settings["claudeMdExcludes"])
            self.assertTrue(any(f.endswith("/.claude/CLAUDE.md") for f in settings["claudeMdExcludes"]))
            self.assertFalse([f for f in settings["claudeMdExcludes"] if "/profiles/" in f])  # their own stays
            self.assertIs(settings["autoMemoryEnabled"], False)
            self.assertIn("guard.py", json.dumps(settings["hooks"]))  # the guard is still there
            self.assertIn("its CLAUDE.md lists where things are", args[1])
        bot = self.profile_bot(extra={"PROFILE_VAULT": "none"})
        bot.ask_claude("hello")
        self.assertNotIn("its CLAUDE.md lists", self.last_call()["args"][1])

    def test_the_owner_keeps_the_notes_and_the_memory(self):
        self.bot.ask_claude("hello")
        args = self.last_call()["args"]
        settings = json.loads(args[args.index("--settings") + 1])
        self.assertNotIn("claudeMdExcludes", settings)
        self.assertNotIn("autoMemoryEnabled", settings)

    def test_without_settings_no_browser_and_no_servers(self):
        for extra in ({}, {"BROWSER": "1"}, {"PROFILE_BROWSER": "1"}):
            bot = self.profile_bot(extra=extra)
            bot.ask_claude("hello")
            call = self.last_call()
            self.assertFalse([t for t in self.allowed_tools(call) if t.startswith("mcp__")])
            self.assertIn("--no-chrome", call["args"])
            self.assertIn("--strict-mcp-config", call["args"])
            self.assertNotIn("--mcp-config", call["args"])

    def test_profile_runs_in_its_folder_with_the_guard_told_the_rules(self):
        bot = self.profile_bot(extra={"PROFILE_VAULT": "read", "PROFILE_ACTIONS": "ask",
                                      "PROFILE_PRIVATE": ".claude/telegram, old/chats"})
        bot.ask_claude("hello")
        call = self.last_call()
        self.assertEqual(call["profile_env"]["AGENT_PROFILE_PRIVATE"], ".claude/telegram\nold/chats")
        home = os.path.realpath(self.vault + "/.agent/profiles/ana")
        self.assertEqual(os.path.realpath(call["cwd"]), home)
        env = call["profile_env"]
        self.assertEqual(os.path.realpath(env["AGENT_PROFILE_DIR"]), home)
        self.assertEqual((env["AGENT_PROFILE_VAULT"], env["AGENT_PROFILE_ACTIONS"], env["AGENT_PROFILE_MCP"]),
                         ("read", "ask", "0"))
        self.assertEqual(os.path.realpath(env["AGENT_VAULT_DIR"]), os.path.realpath(self.vault))
        self.assertEqual(os.path.realpath(call["state_dir"]), home + "/.agent/telegram")

    def test_owner_rules_reach_the_guard_of_owner_and_profiles(self):
        rules = self.vault + "/rules.py"
        for bot in (self.profile_bot(extra={"EXTRA_RULES": rules}), load_bot(self.vault, self.fake, {"EXTRA_RULES": rules})):
            self.assertEqual(bot.child_env()["AGENT_EXTRA_RULES"], rules)
        with mock.patch.dict(os.environ, {"AGENT_EXTRA_RULES": "/leftover.py"}):
            self.assertNotIn("AGENT_EXTRA_RULES", self.profile_bot().child_env())

    def test_profile_has_no_mail_calendar_drive_or_browser_by_default(self):
        bot = self.profile_bot()
        bot.ask_claude("hello")
        tools = self.allowed_tools(self.last_call())
        self.assertIn("Read", tools)
        self.assertFalse([t for t in tools if t.startswith("mcp__")])
        bot = self.profile_bot(extra={"PROFILE_MCP": "1"})
        bot.ask_claude("hello again")
        self.assertTrue([t for t in self.allowed_tools(self.last_call()) if t.startswith("mcp__")])

    def test_browser_only_when_asked_and_allowed(self):
        for extra, flag in (({}, "--no-chrome"), ({"BROWSER": "1"}, "--no-chrome"), ({"PROFILE_MCP": "1"}, "--no-chrome"),
                            ({"BROWSER": "1", "PROFILE_MCP": "1"}, "--chrome")):
            self.profile_bot(extra=extra).ask_claude("hello")
            args = self.last_call()["args"]
            self.assertIn(flag, args, extra)
            self.assertNotIn({"--chrome": "--no-chrome", "--no-chrome": "--chrome"}[flag], args, extra)

    def test_owner_run_is_as_before(self):
        self.bot.ask_claude("hello")
        call = self.last_call()
        self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(self.vault))
        self.assertEqual(call["profile_env"], {})
        self.assertTrue([t for t in self.allowed_tools(call) if t.startswith("mcp__")])

    def test_profile_gets_its_own_soul_and_never_the_owners(self):
        with open(self.vault + "/soul.md", "w") as f:
            f.write("OWNER-SOUL-SECRET")
        os.makedirs(self.vault + "/.agent/profiles/ana")
        with open(self.vault + "/.agent/profiles/ana/soul.md", "w") as f:
            f.write("ANA-SOUL")
        bot = self.profile_bot()
        bot.ask_claude("hello")
        prompt = self.last_call()["args"][1]
        self.assertIn("ANA-SOUL", prompt)
        self.assertNotIn("OWNER-SOUL-SECRET", prompt)
        self.assertIn("Profile 'ana'", prompt)
        self.assertIn("not the owner", prompt)

    def test_profile_note_says_what_is_allowed(self):
        bot = self.profile_bot(extra={"PROFILE_VAULT": "none", "PROFILE_ACTIONS": "deny"})
        note = bot.profile_note()
        self.assertIn("only your own folder", note)
        self.assertIn("cannot send, buy or pay", note)
        self.assertIn("not available", note)
        bot = self.profile_bot(extra={"PROFILE_VAULT": "write", "PROFILE_MCP": "1", "PROFILE_ACTIONS": "ask"})
        note = bot.profile_note()
        self.assertIn("read and edit", note)
        self.assertIn("ask for a Yes", note)

    def test_the_note_tells_every_profile_what_the_guard_refuses(self):
        # told before, so a task does not lose turns on refused commands (seen 2026-12-21)
        for extra in ({}, {"PROFILE_SCRIPTS": "1"}):
            note = self.profile_bot(extra=extra).profile_note()
            for word in ("wildcards", "variables", "python, awk, jq", "Glob and Grep", "Edit", "WebFetch"):
                self.assertIn(word, note)

    def test_printing_only_for_a_profile_that_has_it(self):
        bot = self.profile_bot()
        self.assertNotIn("printer.py", bot.profile_note())
        self.assertEqual(bot.printer_note(), "")  # the owner's printing note is not for a profile
        self.assertEqual(bot.child_env()["AGENT_PROFILE_PRINT"], "0")
        self.assertNotIn("desktop.py", bot.profile_note())
        self.assertEqual(bot.child_env()["AGENT_PROFILE_DESKTOP"], "0")
        desk = self.profile_bot(extra={"PROFILE_DESKTOP": "1"})
        self.assertIn("desktop.py", desk.profile_note())
        self.assertEqual(desk.child_env()["AGENT_PROFILE_DESKTOP"], "1")
        bot = self.profile_bot(extra={"PROFILE_PRINT": "1"})
        self.assertIn("printer.py", bot.profile_note())
        self.assertIn("if it came out", bot.profile_note())
        self.assertEqual(bot.child_env()["AGENT_PROFILE_PRINT"], "1")

    def test_scripts_only_when_switched_on(self):
        bot = self.profile_bot()
        self.assertNotIn("sandbox.py", bot.profile_note())
        self.assertEqual(bot.child_env()["AGENT_PROFILE_SCRIPTS"], "0")
        bot = self.profile_bot(extra={"PROFILE_SCRIPTS": "1"})
        self.assertIn("sandbox.py", bot.profile_note())
        self.assertEqual(bot.child_env()["AGENT_PROFILE_SCRIPTS"], "1")

    def test_photos_only_for_a_profile_that_has_them(self):
        bot = self.profile_bot()
        self.assertNotIn("photos.txt", bot.profile_note())
        self.assertEqual(bot.child_env()["AGENT_PROFILE_PHOTOS"], "")
        bot = self.profile_bot(extra={"PROFILE_PHOTOS": "1"})
        self.assertIn("photos.txt", bot.profile_note())
        self.assertTrue(bot.child_env()["AGENT_PROFILE_PHOTOS"].endswith("Photos Library.photoslibrary"))

    def test_a_profile_always_writes_in_its_language(self):
        bot = self.profile_bot()
        bot.LANGUAGE = "it"
        self.assertIn("ALWAYS write to this person in Italian", bot.profile_note())

    def test_chat_history_and_sessions_are_separate(self):
        owner, ana = self.bot, self.profile_bot()
        owner.ask_claude("owner secret plan")
        ana.ask_claude("ana question")
        owner_chat = open(owner.STATE + "/chat.jsonl").read()
        ana_chat = open(ana.STATE + "/chat.jsonl").read()
        self.assertIn("owner secret plan", owner_chat)
        self.assertNotIn("ana question", owner_chat)
        self.assertIn("ana question", ana_chat)
        self.assertNotIn("owner secret plan", ana_chat)
        self.assertNotEqual(owner.STATE + "/session.json", ana.STATE + "/session.json")
        # a fresh profile session sees only its own recent exchanges
        ana.ask_claude("/new hello again")
        self.assertNotIn("owner secret plan", self.last_call()["args"][1])

    def test_runs_go_to_the_owners_ledger_with_the_profile_name(self):
        ana = self.profile_bot()
        self.bot.ask_claude("one")
        ana.ask_claude("two")
        rows = [json.loads(line) for line in open(self.bot.STATE + "/ledger.jsonl")]
        self.assertEqual([r["profile"] for r in rows], ["", "ana"])
        self.assertFalse(os.path.exists(ana.STATE + "/ledger.jsonl"))

    def test_usage_report_owner_sees_everyone_profile_only_itself(self):
        ana = self.profile_bot()
        self.bot.ask_claude("one")
        ana.ask_claude("two")
        ana.ask_claude("three")
        everyone = self.bot.usage_lib.report(self.bot.USAGE)
        self.assertIn("3 runs", everyone)
        self.assertIn("By person", everyone)
        self.assertIn("ana 6", everyone)
        mine = self.bot.usage_lib.report(self.bot.USAGE, profile="ana")
        self.assertIn("2 runs", mine)
        self.assertNotIn("By person", mine)
        self.bot.handle("/usage")
        ana.handle("/usage")
        self.assertIn("3 runs", self.sent[-2][0])
        self.assertIn("2 runs", self.sent[-1][0])

    def test_profile_does_not_start_filler_jobs_or_send_the_daily_usage_warning(self):
        ana = self.profile_bot()
        calls = []
        ana.background = lambda *a, **k: calls.append(a)
        ana.usage_lib.rising = lambda *a, **k: "Heads up"
        ana.daily_usage_check()
        ana.filler_tick(False)
        self.assertEqual(calls, [])
        self.assertFalse([t for t, _ in self.sent if "Heads up" in t])

    def test_profile_chat_filter_uses_the_profiles_chat_id(self):
        ana = self.profile_bot()
        self.assertEqual((ana.CHAT, ana.TOKEN), (ANA, "456:ana"))
        self.assertNotEqual(ana.CHAT, OWNER)


class TestProfileNight(unittest.TestCase):
    def setUp(self):
        import importlib.util
        import stat
        spec = importlib.util.spec_from_file_location("agent_night_p", os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "automations", "night.py"))
        self.night = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.night)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = os.path.join(self.tmp.name, "vault")
        self.home = self.vault + "/.agent/profiles/ana"
        os.makedirs(self.home + "/.agent/telegram")
        os.makedirs(self.vault + "/.agent/prompts")
        with open(self.vault + "/.agent/prompts/night.md", "w") as f:
            f.write("# Nightly tidy-up\nsteps")
        here = os.path.dirname(os.path.abspath(__file__))
        self.fake = os.path.join(self.tmp.name, "claude")
        with open(self.fake, "w") as f:
            f.write(f"#!/bin/sh\nexec {sys.executable} -I {here}/fake_claude.py \"$@\"\n")
        os.chmod(self.fake, os.stat(self.fake).st_mode | stat.S_IXUSR)
        self.calls = os.path.join(self.tmp.name, "calls.jsonl")
        patcher = mock.patch.dict(os.environ, {"FAKE_CLAUDE_LOG": self.calls})
        patcher.start()
        self.addCleanup(patcher.stop)
        with open(self.home + "/.agent/telegram/chat.jsonl", "w") as f:
            f.write(json.dumps({"t": __import__("time").time(), "ts": "2026-11-12 18:00", "user": "my dentist is on the 3rd",
                                "claude": "noted"}) + "\n")

    def test_profile_night_runs_in_the_profile_folder_with_the_profile_rules(self):
        self.assertEqual(self.night.run(self.home, self.fake, "sonnet", profile="ana", shared=self.vault), 0)
        call = json.loads(open(self.calls).read().splitlines()[-1])
        self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(self.home))
        env = call["profile_env"]
        self.assertEqual((env["AGENT_PROFILE_VAULT"], env["AGENT_PROFILE_ACTIONS"], env["AGENT_PROFILE_MCP"]),
                         ("none", "deny", "0"))
        self.assertEqual(os.path.realpath(env["AGENT_PROFILE_DIR"]), os.path.realpath(self.home))
        self.assertIn("my dentist", call["args"][1])  # the shared night.md is the fallback template
        settings = json.loads(call["args"][call["args"].index("--settings") + 1])
        self.assertIn("claudeMdExcludes", settings)
        self.assertIn("guard.py", json.dumps(settings["hooks"]))
        self.assertTrue(os.path.exists(self.home + "/.agent/telegram/night.log"))

    def test_profile_night_is_told_where_its_files_are(self):
        self.night.run(self.home, self.fake, "sonnet", profile="ana", shared=self.vault)
        call = json.loads(open(self.calls).read().splitlines()[-1])["args"]
        for name in (".agent/telegram/diary.md", ".agent/telegram/commitments.md", ".agent/friction.md", "soul.md"):
            self.assertIn(os.path.join(self.home, *name.split("/")), call[1])
        self.assertIn("There is no CLAUDE.md for you", call[1])
        self.assertEqual(call[call.index("--disallowedTools") + 1], "Bash")
        self.assertLess(call[1].index("## Your folder"), call[1].index("my dentist"))  # instructions before the chat
        with open(self.home + "/CLAUDE.md", "w") as f:
            f.write("table")
        self.assertIn(os.path.join(self.home, "CLAUDE.md"), self.night.profile_note(self.home))

    def test_profile_night_is_charged_to_the_owners_ledger_and_obeys_the_shared_limits(self):
        self.night.run(self.home, self.fake, "sonnet", profile="ana", shared=self.vault)
        rows = [json.loads(line) for line in open(self.vault + "/.agent/telegram/ledger.jsonl")]
        self.assertEqual([(r["who"], r["profile"]) for r in rows], [("night", "ana")])
        # a critical week postpones the profile's tidy-up too, and the exchanges stay for the next night
        with open(self.home + "/.agent/telegram/chat.jsonl", "a") as f:
            f.write(json.dumps({"t": __import__("time").time() + 5, "ts": "2026-11-12 19:00", "user": "new", "claude": "ok"}) + "\n")
        real, usage = self.night.load_lib, self.night.load_lib("usage")
        with mock.patch.object(usage, "current", return_value={"level": "critical"}), \
                mock.patch.object(self.night, "load_lib", side_effect=lambda n: usage if n == "usage" else real(n)):
            before = len(open(self.calls).read().splitlines())
            self.assertEqual(self.night.run(self.home, self.fake, "sonnet", profile="ana", shared=self.vault), 0)
            self.assertEqual(len(open(self.calls).read().splitlines()), before)

    def test_owner_night_has_no_profile_variables(self):
        os.makedirs(self.vault + "/.agent/telegram")
        with open(self.vault + "/.agent/telegram/chat.jsonl", "w") as f:
            f.write(json.dumps({"t": __import__("time").time(), "ts": "2026-11-12 18:00", "user": "x", "claude": "y"}) + "\n")
        with mock.patch.dict(os.environ, {"AGENT_PROFILE_DIR": "/leftover"}):
            self.assertEqual(self.night.run(self.vault, self.fake, "sonnet"), 0)
        self.assertEqual(json.loads(open(self.calls).read().splitlines()[-1])["profile_env"], {})
        self.assertNotIn("## Your folder", json.loads(open(self.calls).read().splitlines()[-1])["args"][1])

    def test_night_guard_gets_the_owner_rules(self):
        self.night.run(self.home, self.fake, "sonnet", profile="ana", shared=self.vault, extra_rules="/r.py")
        self.assertEqual(json.loads(open(self.calls).read().splitlines()[-1])["extra_rules"], "/r.py")
        with open(self.home + "/.agent/telegram/chat.jsonl", "a") as f:  # something new, so the night runs again
            f.write(json.dumps({"t": __import__("time").time() + 5, "ts": "2026-11-12 19:00", "user": "new", "claude": "ok"}) + "\n")
        with mock.patch.dict(os.environ, {"AGENT_EXTRA_RULES": "/leftover.py"}):
            self.night.run(self.home, self.fake, "sonnet", profile="ana", shared=self.vault)
        self.assertEqual(len(open(self.calls).read().splitlines()), 2)
        self.assertEqual(json.loads(open(self.calls).read().splitlines()[-1])["extra_rules"], "")

    def test_profile_name_is_checked_and_the_profile_env_file_is_read(self):
        for bad in ("../x", "Ana", "a b"):
            with self.assertRaises(SystemExit):
                self.night.profile_name(["--profile", bad])
        self.assertEqual(self.night.profile_name(["--profile", "ana"]), "ana")
        self.assertEqual(self.night.profile_name([]), "")
        with tempfile.TemporaryDirectory() as root:
            for name, text in ((".env", "VAULT_DIR=/v\nNIGHT_MODEL=opus\n"), (".env.ana", "NIGHT_MODEL=haiku\n")):
                with open(os.path.join(root, name), "w") as f:
                    f.write(text)
            with mock.patch.object(self.night, "ROOT", root), mock.patch.dict(os.environ, {"AGENT_ENV_DIR": root}):
                self.assertEqual(self.night.load_env("")["NIGHT_MODEL"], "opus")
                env = self.night.load_env("ana")
                self.assertEqual((env["NIGHT_MODEL"], env["VAULT_DIR"]), ("haiku", "/v"))

    def test_main_refuses_a_profile_whose_folder_does_not_exist(self):
        with mock.patch.object(self.night, "profile_name", return_value="nobody"), \
                mock.patch.object(self.night, "load_env", return_value={"VAULT_DIR": self.vault}):
            self.assertEqual(self.night.main(), 1)


class TestAddProfile(unittest.TestCase):
    """install.py add-profile in a copy of the repository, with a stub for the Telegram steps (no network)."""

    def setUp(self):
        import shutil
        self.root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "repo")
        self.home = os.path.join(self.tmp.name, "home")
        self.vault = os.path.join(self.home, "vault")
        os.makedirs(self.home)
        shutil.copytree(os.path.join(self.root, "automations"), os.path.join(self.repo, "automations"))
        shutil.copytree(os.path.join(self.root, "vault"), self.vault)
        shutil.copytree(os.path.join(self.root, "bot"), os.path.join(self.repo, "bot"))
        shutil.copy2(os.path.join(self.root, "install.py"), self.repo)
        shutil.copytree(os.path.join(self.root, "vault", ".agent", "profile_template"),
                        os.path.join(self.repo, "vault", ".agent", "profile_template"))
        with open(os.path.join(self.repo, "automations", "setup_helper.py"), "w") as f:
            f.write("def bot_username(): return 'anabot'\ndef find_chat(seconds, code): return 7007\n")
        with open(self.repo + "/.env", "w") as f:
            f.write(f"TELEGRAM_BOT_TOKEN=111:owner\nTELEGRAM_CHAT_ID=4242\nVAULT_DIR={self.vault}\n"
                    f"CLAUDE_BIN={self.root}/tests/fake_claude.py\nWHISPER_LANG=it\n")

    def run_script(self, *args, extra=None, name="ana"):
        env = {"HOMEBRAIN_LANG": "en", "HOME": self.home, "PATH": "/usr/bin:/bin", "TELEGRAM_BOT_TOKEN": "222:ana"}
        env.update(extra or {})
        if extra and extra.get("TELEGRAM_BOT_TOKEN") == "":
            env.pop("TELEGRAM_BOT_TOKEN")
        cmd = [sys.executable, self.repo + "/install.py", "add-profile"] + ([name] if name else []) + list(args)
        return subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)

    def test_bad_names_and_missing_install_are_refused(self):
        for bad in ("../ana", "Ana", "1ana", "a b", "ana.env", "a" * 25):
            with self.subTest(name=bad):
                r = self.run_script("--yes", "--no-service", name=bad)
                self.assertNotEqual(r.returncode, 0)
        self.assertNotEqual(self.run_script("--yes", name="").returncode, 0)
        os.remove(self.repo + "/.env")
        r = self.run_script("--yes", "--no-service")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("install.py", r.stderr)

    def test_creates_private_settings_and_a_folder_from_the_template(self):
        r = self.run_script("--yes", "--no-service", extra={"TELEGRAM_CHAT_ID": "7007"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        env_file = self.repo + "/.env.ana"
        self.assertEqual(stat.S_IMODE(os.stat(env_file).st_mode), 0o600)
        text = open(env_file).read()
        for line in ("TELEGRAM_BOT_TOKEN=222:ana", "TELEGRAM_CHAT_ID=7007", "PROFILE_VAULT=read",
                     "PROFILE_ACTIONS=ask", "PROFILE_MCP=0", "WHISPER_LANG=it"):
            self.assertIn(line, text)
        home = self.vault + "/.agent/profiles/ana"
        self.assertEqual(stat.S_IMODE(os.stat(home).st_mode), 0o700)
        self.assertIn("assistant of ana", open(home + "/soul.md").read())
        self.assertNotIn("__NAME__", open(home + "/CLAUDE.md").read())
        self.assertTrue(os.path.isdir(home + "/01_wiki") and os.path.isfile(home + "/00_inbox/scratch.md"))
        self.assertIn("--profile ana", r.stdout)

    def test_options_are_checked_and_can_come_from_the_environment(self):
        r = self.run_script("--yes", "--no-service",
                            extra={"TELEGRAM_CHAT_ID": "7007", "PROFILE_VAULT": "none", "PROFILE_ACTIONS": "deny"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = open(self.repo + "/.env.ana").read()
        self.assertIn("PROFILE_VAULT=none", text)
        self.assertIn("PROFILE_ACTIONS=deny", text)
        for var, value in (("PROFILE_VAULT", "all"), ("PROFILE_ACTIONS", "maybe"), ("PROFILE_MCP", "2")):
            with self.subTest(var=var):
                r = self.run_script("--yes", "--no-service", name="bea", extra={"TELEGRAM_CHAT_ID": "8008", var: value})
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse(os.path.exists(self.repo + "/.env.bea"))

    def test_second_run_keeps_the_soul_and_the_settings_but_leaves_a_backup(self):
        self.run_script("--yes", "--no-service", extra={"TELEGRAM_CHAT_ID": "7007", "PROFILE_VAULT": "write"})
        soul = self.vault + "/.agent/profiles/ana/soul.md"
        with open(soul, "a") as f:
            f.write("\nI love tomatoes.\n")
        r = self.run_script("--yes", "--no-service", extra={"TELEGRAM_BOT_TOKEN": ""})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("I love tomatoes.", open(soul).read())
        self.assertIn("PROFILE_VAULT=write", open(self.repo + "/.env.ana").read())
        self.assertEqual(stat.S_IMODE(os.stat(self.repo + "/.env.ana.bak").st_mode), 0o600)

    def test_a_token_or_chat_id_already_in_use_is_refused(self):
        r = self.run_script("--yes", "--no-service", extra={"TELEGRAM_BOT_TOKEN": "111:owner", "TELEGRAM_CHAT_ID": "7007"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already belongs", r.stderr)
        self.assertFalse(os.path.exists(self.repo + "/.env.ana"))
        r = self.run_script("--yes", "--no-service", extra={"TELEGRAM_CHAT_ID": "4242"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("your own chat id", r.stderr)
        self.run_script("--yes", "--no-service", extra={"TELEGRAM_CHAT_ID": "7007"})
        r = self.run_script("--yes", "--no-service", name="bea", extra={"TELEGRAM_CHAT_ID": "8008"})
        self.assertNotEqual(r.returncode, 0)  # bea tried the token of ana
        self.assertIn(".env.ana", r.stderr)

    def test_chat_id_must_be_a_number(self):
        r = self.run_script("--yes", "--no-service", extra={"TELEGRAM_CHAT_ID": "7\nCLAUDE_BIN=/tmp/evil"})
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.repo + "/.env.ana"))

    def test_remove_deletes_the_settings_and_keeps_the_notes(self):
        self.run_script("--yes", "--no-service", extra={"TELEGRAM_CHAT_ID": "7007"})
        r = self.run_script("--remove", "--no-service")  # no real service manager in a test
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.repo + "/.env.ana"))
        self.assertTrue(os.path.isfile(self.vault + "/.agent/profiles/ana/soul.md"))
        self.assertIn("still in the vault", r.stdout)

    def test_launch_agent_templates_start_the_profile_and_are_valid_plists(self):
        import plistlib
        helper = os.path.join(self.root, "automations", "setup_helper.py")
        for template, extra in (("profile-bot", []), ("profile-night", ["MINUTE=17"])):
            out = os.path.join(self.tmp.name, template + ".plist")
            r = subprocess.run([sys.executable, "-I", helper, "plist",
                                os.path.join(self.root, "automations", "launchd", template + ".plist.template"), out,
                                "LABEL=local.x.ana", "REPO=/r", "PATH=/usr/bin", "LOGDIR=/l", "PROFILE=ana"] + extra,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out, "rb") as f:
                data = plistlib.load(f)
            args = data["ProgramArguments"]
            self.assertEqual(args[-2:], ["--profile", "ana"])
            self.assertIn("ana", data["StandardOutPath"])
        self.assertEqual(data["StartCalendarInterval"], {"Hour": 23, "Minute": 17})


if __name__ == "__main__":
    unittest.main()
