"""Tests for automations/setup_helper.py and install.py. Standard library only, no network.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import json
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import importlib.util
from datetime import datetime
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "automations"))
import setup_helper as helper  # noqa: E402
import service  # noqa: E402

TEMPLATE = os.path.join(ROOT, "automations", "launchd", "bot.plist.template")


def load_installer():
    spec = importlib.util.spec_from_file_location("t_install", os.path.join(ROOT, "install.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestSchedule(unittest.TestCase):
    # 2026-11-14 is a Saturday
    NOW = datetime(2026, 11, 14, 9, 0)

    def test_next_slot_is_later_today_when_the_time_has_not_passed(self):
        self.assertEqual(helper.next_slot("18:00", "day", self.NOW), datetime(2026, 11, 14, 18, 0))

    def test_next_slot_is_tomorrow_when_the_time_has_passed(self):
        self.assertEqual(helper.next_slot("07:30", "day", self.NOW), datetime(2026, 11, 15, 7, 30))

    def test_weekdays_skip_the_weekend(self):
        self.assertEqual(helper.next_slot("07:30", "weekdays", self.NOW), datetime(2026, 11, 16, 7, 30))

    def test_next_weekday_finds_the_right_day(self):
        at = helper.next_weekday(0, "08:00", self.NOW)  # Monday
        self.assertEqual((at.weekday(), at.hour), (0, 8))
        self.assertGreater(at, self.NOW)

    def test_example_schedule_is_never_in_the_past(self):
        example = json.load(open(helper.EXAMPLE))
        tasks = helper.build_schedule(example, self.NOW)
        self.assertEqual(len(tasks), len([t for t in example if t.get("enabled") is not False]))
        self.assertTrue(any(t.get("enabled") is False for t in example))
        self.assertFalse(any("enabled" in t for t in tasks))
        for t in tasks:
            self.assertGreater(datetime.strptime(t["at"], "%Y-%m-%d %H:%M"), self.NOW)
            self.assertTrue(t["text"])

    def test_example_tasks_point_at_prompts_that_exist(self):
        for t in json.load(open(helper.EXAMPLE)):
            for word in t["text"].split():
                if word.endswith(".md.") or word.endswith(".md"):
                    self.assertTrue(os.path.exists(os.path.join(ROOT, "vault", word.rstrip("."))), word)

    def test_schedule_writes_once_and_keeps_an_existing_file(self):
        with tempfile.TemporaryDirectory() as vault:
            helper.schedule(vault)
            path = os.path.join(vault, ".agent", "telegram", "scheduled.json")
            self.assertTrue(json.load(open(path)))
            open(path, "w").write("[]")
            helper.schedule(vault)
            self.assertEqual(open(path).read(), "[]")


class TestPlist(unittest.TestCase):
    def fill(self, **values):
        base = {"LABEL": "local.test.bot", "REPO": "/tmp/repo", "PATH": "/usr/bin:/bin", "LOGDIR": "/tmp/logs"}
        base.update(values)
        out = tempfile.NamedTemporaryFile(suffix=".plist", delete=False)
        out.close()
        self.addCleanup(os.remove, out.name)
        pairs = [f"{k}={v}" for k, v in base.items()]
        helper.fill_plist(TEMPLATE, out.name, pairs)
        return out.name

    def placeholders(self):
        import re
        return sorted(set(re.findall(r"__([A-Z_]+)__", open(TEMPLATE).read())))

    def test_filled_template_is_a_valid_plist(self):
        path = self.fill()
        data = plistlib.load(open(path, "rb"))
        self.assertEqual(data["Label"], "local.test.bot")
        self.assertTrue(data["KeepAlive"])
        self.assertEqual(data["ProgramArguments"][-1], "/tmp/repo/bot/telegram_listener.py")

    def test_special_characters_are_escaped(self):
        path = self.fill(REPO="/tmp/a&b <c>")
        data = plistlib.load(open(path, "rb"))
        self.assertEqual(data["WorkingDirectory"], "/tmp/a&b <c>")

    def test_unfilled_placeholder_is_an_error(self):
        out = tempfile.mktemp()
        with self.assertRaises(SystemExit) as ctx:
            helper.fill_plist(TEMPLATE, out, ["LABEL=x"])
        self.assertIn("not filled", str(ctx.exception))
        self.assertFalse(os.path.exists(out))

    def test_template_uses_only_the_documented_placeholders(self):
        self.assertTrue(set(self.placeholders()) <= {"LABEL", "REPO", "PATH", "LOGDIR"}, self.placeholders())


class TestNightPlist(unittest.TestCase):
    TEMPLATE = os.path.join(ROOT, "automations", "launchd", "night.plist.template")

    def test_is_a_daily_job_that_runs_the_night_script(self):
        out = tempfile.NamedTemporaryFile(suffix=".plist", delete=False)
        out.close()
        self.addCleanup(os.remove, out.name)
        helper.fill_plist(self.TEMPLATE, out.name, ["LABEL=local.test.night", "REPO=/tmp/repo",
                                                    "PATH=/usr/bin:/bin", "LOGDIR=/tmp/logs"])
        data = plistlib.load(open(out.name, "rb"))
        self.assertEqual(data["ProgramArguments"][-1], "/tmp/repo/automations/night.py")
        self.assertEqual(data["StartCalendarInterval"], {"Hour": 23, "Minute": 0})
        self.assertNotIn("KeepAlive", data)
        self.assertNotIn("RunAtLoad", data)

    def test_uses_only_the_documented_placeholders(self):
        import re
        found = set(re.findall(r"__([A-Z_]+)__", open(self.TEMPLATE).read()))
        self.assertTrue(found <= {"LABEL", "REPO", "PATH", "LOGDIR"}, found)

    def test_installer_sets_up_the_night_agent(self):
        import service
        night = [j for j in service.owner_jobs() if j.name == "night"][0]
        self.assertEqual((night.label, night.template), ("local.homebrain.night", "night"))


class TestTelegramHelpers(unittest.TestCase):
    def test_token_is_never_taken_from_arguments(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": ""}):
            with self.assertRaises(SystemExit) as ctx:
                helper.api("getMe")
        self.assertIn("TELEGRAM_BOT_TOKEN", str(ctx.exception))

    def test_find_chat_prints_the_private_chat_and_skips_old_messages(self):
        calls = []

        def fake_api(method, http_timeout=30, **params):
            calls.append(params)
            if params.get("offset") == -1:
                return [{"update_id": 10}]
            if params.get("offset") == 11 and params.get("timeout", 0) > 0:
                return [{"update_id": 11, "message": {"chat": {"id": 777, "type": "group"}, "text": "/start 482913"}},
                        {"update_id": 12, "message": {"chat": {"id": 666, "type": "private"}, "text": "hi"}},
                        {"update_id": 13, "message": {"chat": {"id": 555, "type": "private"},
                                                      "text": "/start 482913"}}]
            return []

        with mock.patch.object(helper, "api", fake_api):
            self.assertEqual(helper.find_chat(30, "482913"), 555)  # 666 wrote first but without the code
        self.assertEqual(calls[1]["offset"], 11)  # started after the message that was already there

    def test_find_chat_needs_a_code(self):
        with mock.patch.dict(os.environ, {"SETUP_CODE": ""}):
            with self.assertRaises(SystemExit) as ctx:
                helper.main(["find-chat"])
        self.assertIn("SETUP_CODE", str(ctx.exception))

    def test_find_chat_gives_up_after_the_deadline(self):
        with mock.patch.object(helper, "api", lambda *a, **k: []):
            with self.assertRaises(SystemExit):
                helper.find_chat(0, "123456")

    def test_send_test_needs_a_chat_id(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": ""}):
            with self.assertRaises(SystemExit):
                helper.send_test()

    def test_unknown_command_prints_usage(self):
        with self.assertRaises(SystemExit) as ctx:
            helper.main(["nonsense"])
        self.assertIn("setup_helper.py", str(ctx.exception))


class TestInstaller(unittest.TestCase):
    def test_old_shell_scripts_still_work_as_wrappers(self):
        for name, command in (("install.sh", "install.py"), ("uninstall.sh", "install.py uninstall"),
                              ("add-profile.sh", "install.py add-profile")):
            path = os.path.join(ROOT, name)
            r = subprocess.run(["sh", "-n", path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{name}: {r.stderr}")
            self.assertTrue(os.access(path, os.X_OK), name)
            self.assertIn(command, open(path).read())

    def test_installer_stops_without_a_token_when_not_interactive(self):
        # Nothing is installed: it must fail early and say why, without touching the real HOME
        with tempfile.TemporaryDirectory() as home:
            fake = os.path.join(HERE, "fake_claude.py")
            env = {"HOMEBRAIN_LANG": "en", "HOMEBRAIN_VOICE": "0", "HOME": home, "PATH": "/usr/bin:/bin", "SKIP_CLAUDE_CHECK": "1", "CLAUDE_BIN": fake,
                   "VAULT_DIR": home + "/vault"}
            r = subprocess.run([sys.executable, os.path.join(ROOT, "install.py"), "--yes", "--no-service"], env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("token", (r.stdout + r.stderr).lower())
            self.assertFalse(os.path.exists(home + "/Library/LaunchAgents"))

    def run_installer_copy(self, tmp, extra_env, old_env=None):
        # A copy of the installer with a stub helper, so the Telegram steps run without network
        repo = os.path.join(tmp, "repo")
        shutil.copytree(os.path.join(ROOT, "vault"), os.path.join(repo, "vault"))
        shutil.copytree(os.path.join(ROOT, "vault-it"), os.path.join(repo, "vault-it"))
        shutil.copytree(os.path.join(ROOT, "automations"), os.path.join(repo, "automations"))
        shutil.copytree(os.path.join(ROOT, "bot"), os.path.join(repo, "bot"))
        shutil.copy2(os.path.join(ROOT, "install.py"), repo)
        if old_env is not None:
            with open(os.path.join(repo, ".env"), "w") as f:
                f.write(old_env)
            os.chmod(os.path.join(repo, ".env"), 0o644)  # as after a hand copy of .env.example
        with open(os.path.join(repo, "automations", "setup_helper.py"), "w") as f:
            f.write("def bot_username(): return 'testbot'\n"
                    "def find_chat(seconds, code): return 4242\n"
                    "def schedule(vault, example=None, say=None): print('schedule skipped', example)\n"
                    "def send_test(): print('test message skipped')\n")
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        env = {"HOMEBRAIN_LANG": "en", "HOMEBRAIN_VOICE": "0", "HOME": home, "PATH": "/usr/bin:/bin", "SKIP_CLAUDE_CHECK": "1",
               "CLAUDE_BIN": os.path.join(HERE, "fake_claude.py"), "TELEGRAM_BOT_TOKEN": "123:test",
               "VAULT_DIR": home + "/vault"}
        env.update(extra_env)
        r = subprocess.run([sys.executable, os.path.join(repo, "install.py"), "--yes", "--no-service"], env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        return repo, home, r

    def test_help_shows_only_the_usage(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "install.py"), "--help"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        for word in ("--no-service", "add-profile", "uninstall", "py install.py"):
            self.assertIn(word, r.stdout)
        self.assertNotIn("import", r.stdout)

    def test_installer_makes_env_and_vault_private_even_if_env_existed(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, home, r = self.run_installer_copy(tmp, {}, old_env="TELEGRAM_BOT_TOKEN=old\n")
            env_file = os.path.join(repo, ".env")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(stat.S_IMODE(os.stat(env_file).st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(os.stat(env_file + ".bak").st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(os.stat(home + "/vault").st_mode), 0o700)
            self.assertIn("TELEGRAM_CHAT_ID=4242", open(env_file).read())

    def test_language_comes_from_the_system_and_can_be_forced(self):
        text = load_installer().text
        self.assertEqual(text.system_language({"LANG": "it_IT.UTF-8"}), "it")
        self.assertEqual(text.system_language({"LANG": "C.UTF-8", "LANGUAGE": "de"}), "de")
        self.assertEqual(text.system_language({"HOMEBRAIN_LANG_DEFAULT": "it", "LANG": "en_US"}), "it")
        self.assertEqual(text.system_language({}, getlocale=lambda: ("Italian_Italy", "1252")), "it")  # Windows
        self.assertEqual(text.system_language({}, getlocale=lambda: (None, None)), "en")
        self.assertEqual(text.supported("de_DE"), "")
        self.assertEqual(text.t("it", "browser_ask"), "Configuro il browser adesso?")
        self.assertEqual(text.t("it", "lang_step"), "Language / Lingua")  # falls back to English
        for key, entry in text.TEXT.items():
            self.assertIn("en", entry, key)

    def test_choose_language_asks_first_with_the_system_default(self):
        inst = load_installer()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(inst, "ENV_FILE", Path(tmp, ".env")), \
                mock.patch("sys.stdout"), mock.patch.dict(os.environ, {"HOMEBRAIN_LANG": "", "LANG": "it_IT.UTF-8",
                                                                      "LC_ALL": "", "LC_MESSAGES": "",
                                                                      "HOMEBRAIN_LANG_DEFAULT": ""}):
            ui = inst.Ui(assume_yes=True)
            self.assertEqual(inst.choose_language(ui), "it")  # --yes: the system default, no question
            ui.interactive = True
            with mock.patch("builtins.input", return_value="") as asked:
                self.assertEqual(inst.choose_language(ui), "it")  # Enter keeps it
            self.assertIn("[it]", asked.call_args[0][0])
            with mock.patch("builtins.input", return_value="en"):
                self.assertEqual(inst.choose_language(ui), "en")
            with mock.patch.dict(os.environ, {"HOMEBRAIN_LANG": "en"}), mock.patch("builtins.input") as asked:
                self.assertEqual(inst.choose_language(ui), "en")
            asked.assert_not_called()

    def test_italian_install_writes_the_language_and_speaks_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, home, r = self.run_installer_copy(tmp, {"HOMEBRAIN_LANG": "it"})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            env = open(os.path.join(repo, ".env")).read()
            self.assertIn("LANGUAGE=it", env)
            self.assertIn("WHISPER_LANG=it", env)
            self.assertIn("Bot Telegram", r.stdout)
            vault = os.path.join(home, "vault")
            self.assertIn("Non ho ancora un nome", open(os.path.join(vault, "soul.md"), encoding="utf-8").read())
            self.assertIn("# Come rispondere su Telegram",
                          open(os.path.join(vault, ".agent", "prompts", "chat.md"), encoding="utf-8").read())
            self.assertTrue(os.path.isfile(os.path.join(vault, ".agent", "prompts", "night.md")))  # the rest in English

    def test_background_job_lines_and_scheduled_note_in_the_chosen_language(self):
        inst = load_installer()
        jobs = service.owner_jobs() + [service.awake_job()] + service.profile_jobs("ana")
        inst.LANG[0] = "en"
        for job in jobs:
            self.assertEqual(inst.job_line(job), job.what)  # the table matches the English of service.py
        inst.LANG[0] = "it"
        lines = [inst.job_line(job) for job in jobs]
        for job, line in zip(jobs, lines):
            self.assertNotEqual(line, job.what, job.name)
        self.assertIn("il bot è attivo", lines[0])
        self.assertIn("alle 19:00", " ".join(lines))
        said = []
        with tempfile.TemporaryDirectory() as tmp:
            say = lambda key, **v: said.append(inst.T("sched_" + key, **v))
            helper.schedule(tmp, [], say=say)
            helper.schedule(tmp, [], say=say)
        self.assertTrue(said[0].startswith("scritte 0 attività"))
        self.assertTrue(said[1].startswith("tengo il tuo"))
        ui = inst.Ui(assume_yes=True, lang="it")
        with mock.patch.dict(os.environ, {"HOMEBRAIN_CONNECTORS": "0"}), mock.patch("sys.stdout") as out:
            self.assertFalse(inst.setup_connectors(ui, "claude"))
        self.assertIn("spenti (HOMEBRAIN_CONNECTORS=0)", "".join(str(c) for c in out.write.call_args_list))
        inst.LANG[0] = "en"

    def test_voice_language_follows_the_chosen_language(self):
        inst = load_installer()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(inst, "ENV_FILE", Path(tmp, ".env")), \
                mock.patch.dict(os.environ, {"WHISPER_LANG": ""}):
            self.assertEqual(inst.whisper_language("it"), "it")  # no .env yet
            Path(tmp, ".env").write_text("LANGUAGE=en\nWHISPER_LANG=en\n")
            self.assertEqual(inst.whisper_language("it"), "it")  # the language changed: voice notes follow it
            Path(tmp, ".env").write_text("LANGUAGE=it\nWHISPER_LANG=es\n")
            self.assertEqual(inst.whisper_language("it"), "es")  # same language: the one set before stays
            os.environ["WHISPER_LANG"] = "de"
            self.assertEqual(inst.whisper_language("it"), "de")  # set for this run: it wins

    def test_old_english_examples_in_an_existing_vault_are_replaced(self):
        inst = load_installer()
        old_claude = "# Second brain of Alex Doe\n- Answer short, with Alex's habits in `soul.md`.\n"
        old_soul = "# Juno\n\nI am Juno, the assistant of Alex Doe.\n"
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stdout"):
            vault = Path(tmp)
            (vault / "CLAUDE.md").write_text(old_claude, encoding="utf-8")
            (vault / "soul.md").write_text(old_soul, encoding="utf-8")
            ui = inst.Ui(assume_yes=True, lang="it")
            inst.refresh_example_files(ui, vault)
            italian = Path(ROOT, "vault-it")
            self.assertEqual((vault / "CLAUDE.md").read_text(encoding="utf-8"),
                             (italian / "CLAUDE.md").read_text(encoding="utf-8"))
            self.assertEqual((vault / "soul.md").read_text(encoding="utf-8"),
                             (italian / "soul.md").read_text(encoding="utf-8"))
            self.assertEqual((vault / "soul.md.bak").read_text(encoding="utf-8"), old_soul)
            self.assertEqual((vault / "CLAUDE.md.bak").read_text(encoding="utf-8"), old_claude)
            # the English starter as shipped also counts as an example for an Italian install
            shutil.copy2(Path(ROOT, "vault", "soul.md"), vault / "soul.md")
            self.assertEqual([p.name for p, _ in inst.example_files(vault, "it")], ["soul.md"])
            self.assertEqual(inst.example_files(vault, "en"), [])
            # a soul the person changed stays, and asking with a No changes nothing
            (vault / "soul.md").write_text("# Mine\n", encoding="utf-8")
            self.assertEqual(inst.example_files(vault, "it"), [])
            (vault / "CLAUDE.md").write_text(old_claude, encoding="utf-8")
            ui.interactive = True
            with mock.patch("builtins.input", return_value="n"):
                inst.refresh_example_files(ui, vault)
            self.assertEqual((vault / "CLAUDE.md").read_text(encoding="utf-8"), old_claude)

    def test_starting_vault_has_no_example_persona(self):
        for folder in ("vault", "vault-it"):
            for dirpath, _, files in os.walk(os.path.join(ROOT, folder)):
                for name in files:
                    text = open(os.path.join(dirpath, name), encoding="utf-8").read()
                    for word in ("Juno", "Alex", "Springfield"):
                        self.assertNotIn(word, text, os.path.join(dirpath, name))
        with tempfile.TemporaryDirectory() as tmp:
            repo, home, r = self.run_installer_copy(tmp, {})
            soul = open(os.path.join(home, "vault", "soul.md")).read()
            self.assertIn("I do not have a name yet", soul)

    def test_long_lived_login_is_typed_hidden_and_gets_a_reminder(self):
        inst = load_installer()
        ui = inst.Ui(lang="it")
        ui.interactive = True
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(inst, "ENV_FILE", Path(tmp, ".env")), \
                mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": ""}), mock.patch("sys.stdout") as out:
            token = "sk-ant-oat01-" + "x" * 30
            with mock.patch("builtins.input", return_value="s"), mock.patch.object(inst.subprocess, "run") as run, \
                    mock.patch.object(inst.getpass, "getpass", return_value=token):
                got, expiry = inst.setup_login(ui, "/bin/claude")
            self.assertEqual(run.call_args[0][0], ["/bin/claude", "setup-token"])
            self.assertEqual(got, token)
            self.assertEqual((expiry - inst.date.today()).days, 365)
            self.assertNotIn(token, "".join(str(c) for c in out.write.call_args_list))  # never echoed
            with mock.patch("builtins.input", return_value="s"), mock.patch.object(inst.subprocess, "run"), \
                    mock.patch.object(inst.getpass, "getpass", return_value="hello"):
                self.assertEqual(inst.setup_login(ui, "/bin/claude"), ("", None))
            vault = Path(tmp, "vault")
            inst.add_reminder(vault, "2027-11-05 09:00", "renew")
            inst.add_reminder(vault, "2027-11-06 09:00", "again")
            tasks = json.loads((vault / ".agent/telegram/scheduled.json").read_text())
            self.assertEqual([t["text"] for t in tasks], ["renew", "again"])

    def test_connectors_are_read_from_claude_mcp_list(self):
        inst = load_installer()
        listing = "claude.ai Gmail: https://gmail.mcp.claude.com/mcp - Connected\nclaude.ai Google Drive: ... - Connected\n"
        with mock.patch.object(inst.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, listing, "")):
            self.assertEqual(inst.connected_accounts("/bin/claude"), ["Gmail", "Google Drive"])
        with mock.patch.dict(os.environ, {"HOMEBRAIN_CONNECTORS": "1"}), mock.patch("sys.stdout"):
            self.assertTrue(inst.setup_connectors(inst.Ui(assume_yes=True), "/bin/claude"))
        with mock.patch.dict(os.environ, {"HOMEBRAIN_CONNECTORS": ""}), mock.patch("sys.stdout"):
            self.assertFalse(inst.setup_connectors(inst.Ui(assume_yes=True), "/bin/claude"))

    def test_keep_awake_per_system(self):
        inst = load_installer()
        ui = inst.Ui(assume_yes=True)
        with mock.patch("sys.stdout") as out, mock.patch.dict(os.environ, {"HOMEBRAIN_AWAKE": "1"}):
            with mock.patch.object(sys, "platform", "darwin"):
                self.assertTrue(inst.setup_awake(ui))
            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(
                    inst.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "denied")) as run:
                self.assertFalse(inst.setup_awake(ui))
            self.assertEqual(run.call_args[0][0], ["powercfg", "/change", "standby-timeout-ac", "0"])
            printed = "".join(str(c) for c in out.write.call_args_list)
            self.assertIn("Screen and sleep", printed)
            self.assertIn("lid", printed)
        job = service.awake_job()
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "a.plist")
            service.fill_template(os.path.join(ROOT, "automations", "launchd", "awake.plist.template"), out,
                                  {"LABEL": job.label, "LOGDIR": tmp, "REPO": tmp, "PATH": "/usr/bin"})
            self.assertEqual(plistlib.load(open(out, "rb"))["ProgramArguments"], ["/usr/bin/caffeinate", "-s"])

    def test_starter_routines_in_the_chosen_language(self):
        inst = load_installer()
        ui = inst.Ui(assume_yes=True, lang="it")
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stdout"), \
                mock.patch.dict(os.environ, {"HOMEBRAIN_ROUTINES": ""}):
            tasks = inst.setup_routines(ui, Path(tmp), connected=False)
            self.assertEqual([t["time"] for t in tasks], ["07:00", "08:00"])
            self.assertIn("Controllo del mattino", tasks[0]["text"])
            self.assertIn("solo le note", tasks[0]["text"])
            self.assertEqual(tasks[1]["weekday"], 1)
            built = helper.build_schedule(tasks)
            self.assertEqual(built[0]["repeat"], "weekdays")
            with mock.patch.dict(os.environ, {"HOMEBRAIN_ROUTINES": "0"}):
                self.assertEqual(inst.setup_routines(ui, Path(tmp), connected=True), [])
            path = Path(tmp, ".agent", "telegram", "scheduled.json")
            path.parent.mkdir(parents=True)
            path.write_text("[]")
            self.assertIsNone(inst.setup_routines(ui, Path(tmp), connected=True))

    def test_windows_installs_git_by_default_and_goes_on_without_it(self):
        inst = load_installer()
        env = {"CLAUDE_BIN": os.path.join(HERE, "fake_claude.py"), "SKIP_CLAUDE_CHECK": "1", "HOMEBRAIN_LANG": "en",
               "CLAUDE_CODE_GIT_BASH_PATH": "", "HOMEBRAIN_GIT": ""}
        with mock.patch.dict(os.environ, env), mock.patch("sys.stdout") as out, \
                mock.patch.object(inst.portable, "windows", return_value=True), \
                mock.patch.object(inst.portable, "macos", return_value=False):
            # nothing works: one note line, and the setup goes on (Claude Code uses its PowerShell tool)
            with mock.patch.object(inst.portable, "find_git_bash", return_value=""), \
                    mock.patch.object(inst.gitsetup, "install_portable", return_value="") as portable_git, \
                    mock.patch.object(inst.gitsetup, "install_winget") as winget:
                inst.check_requirements(inst.Ui(assume_yes=True))
            self.assertIn(os.path.join(".local", "share", "homebrain", "git"), portable_git.call_args[0][0])
            winget.assert_called_once()
            self.assertNotIn("CLAUDE_CODE_GIT_BASH_PATH", os.environ)
            self.assertIn("Claude Code uses PowerShell instead", "".join(str(c) for c in out.write.call_args_list))
            # PortableGit unpacked: its bash is used and written to .env
            with mock.patch.object(inst.portable, "find_git_bash", return_value=""), \
                    mock.patch.object(inst.gitsetup, "install_portable", return_value="C:\\pg\\bin\\bash.exe"):
                inst.check_requirements(inst.Ui(assume_yes=True))
            self.assertEqual(os.environ["CLAUDE_CODE_GIT_BASH_PATH"], "C:\\pg\\bin\\bash.exe")
            # HOMEBRAIN_GIT=0 skips the download
            os.environ["HOMEBRAIN_GIT"] = "0"
            with mock.patch.object(inst.portable, "find_git_bash", return_value=""), \
                    mock.patch.object(inst.gitsetup, "install_portable") as portable_git:
                inst.check_requirements(inst.Ui(assume_yes=True))
            portable_git.assert_not_called()
            with mock.patch.object(inst.portable, "find_git_bash", return_value="D:\\Git\\bin\\bash.exe"):
                inst.check_requirements(inst.Ui(assume_yes=True))
                self.assertEqual(os.environ["CLAUDE_CODE_GIT_BASH_PATH"], "D:\\Git\\bin\\bash.exe")

    def test_portable_git_is_checked_before_it_is_unpacked(self):
        import hashlib
        gs = load_installer().gitsetup
        data = b"fake PortableGit"
        good = hashlib.sha256(data).hexdigest()
        release = {"assets": [
            {"name": "PortableGit-2.50.0-64-bit.7z.exe", "browser_download_url": "https://x/64.exe",
             "digest": "sha256:" + good},
            {"name": "PortableGit-2.50.0-arm64.7z.exe", "browser_download_url": "https://x/arm.exe"},
            {"name": "Git-2.50.0-64-bit.exe", "browser_download_url": "https://x/setup.exe", "digest": "sha256:" + good}],
            "body": "PortableGit-2.50.0-arm64.7z.exe | " + "a" * 64}
        self.assertEqual(gs.portable_asset(release, "AMD64"), ("PortableGit-2.50.0-64-bit.7z.exe", "https://x/64.exe", good))
        self.assertEqual(gs.portable_asset(release, "ARM64")[2], "a" * 64)  # the hash from the release notes
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "git")
            ran = []

            def run(cmd, **kw):
                ran.append(cmd)
                os.makedirs(os.path.join(dest, "bin"), exist_ok=True)
                open(os.path.join(dest, "bin", "bash.exe"), "w").close()

            get = lambda url, timeout=0: json.dumps(release).encode() if url == gs.LATEST else data
            self.assertEqual(gs.install_portable(dest, "AMD64", get, run), os.path.join(dest, "bin", "bash.exe"))
            self.assertEqual(ran[0][1:], ["-o" + dest, "-y"])
            ran.clear()
            bad = lambda url, timeout=0: json.dumps(release).encode() if url == gs.LATEST else b"tampered"
            self.assertEqual(gs.install_portable(os.path.join(tmp, "g2"), "AMD64", bad, run), "")
            self.assertEqual(ran, [])  # a wrong hash is never run

    def test_restart_and_uninstall_move_services_from_the_old_name_in_one_line(self):
        inst = load_installer()
        svc = mock.Mock(available=lambda: True, installed=lambda: ["bot", "bot.bea"])
        with mock.patch.object(inst.service, "backend", return_value=svc), \
                mock.patch.object(inst.service, "migrate", return_value=["bot", "bot.bea"]) as migrate, \
                mock.patch.dict(os.environ, {"HOMEBRAIN_LANG": "en"}), mock.patch("sys.stdout") as out:
            inst.restart(inst.Args(["restart"]))
            self.assertTrue(migrate.call_args[0][2])  # reinstalled under the new names
            inst.uninstall(inst.Args(["uninstall"]))
            self.assertFalse(migrate.call_args[0][2])  # only removed
        printed = "".join(str(c) for c in out.write.call_args_list)
        self.assertIn("services renamed to homebrain: bot, bot.bea", printed)
        self.assertEqual([c[0][0] for c in svc.restart.call_args_list], ["bot", "bot.bea"])

    def test_browser_is_on_by_default_in_unattended_mode_and_off_when_asked(self):
        inst = load_installer()
        ui = inst.Ui(assume_yes=True)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(inst, "ENV_FILE", Path(tmp, ".env")), \
                mock.patch("sys.stdout"), mock.patch.object(inst.portable, "find_chrome", return_value="/opt/chrome"):
            with mock.patch.dict(os.environ, {"HOMEBRAIN_BROWSER": ""}):
                self.assertEqual(inst.setup_browser(ui), "1")
            with mock.patch.dict(os.environ, {"HOMEBRAIN_BROWSER": "0"}):
                self.assertEqual(inst.setup_browser(ui), "0")
            with mock.patch.dict(os.environ, {"HOMEBRAIN_BROWSER": ""}), \
                    mock.patch.object(inst.portable, "find_chrome", return_value=""):
                self.assertEqual(inst.setup_browser(ui), "0")  # no Chrome on this computer

    def test_browser_step(self):
        inst = load_installer()
        ui = inst.Ui(assume_yes=True)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(inst, "ENV_FILE", Path(tmp, ".env")), \
                mock.patch("sys.stdout"):
            with mock.patch.dict(os.environ, {"HOMEBRAIN_BROWSER": "1"}), \
                    mock.patch.object(inst.portable, "find_chrome", return_value="/opt/chrome"):
                self.assertEqual(inst.setup_browser(ui), "1")
            with mock.patch.dict(os.environ, {"HOMEBRAIN_BROWSER": "1"}), \
                    mock.patch.object(inst.portable, "find_chrome", return_value=""):
                self.assertEqual(inst.setup_browser(ui), "0")  # no Chrome, no browser
            Path(tmp, ".env").write_text("BROWSER=1\n")
            with mock.patch.dict(os.environ, {"HOMEBRAIN_BROWSER": ""}):
                self.assertEqual(inst.setup_browser(ui), "1")  # kept from .env on a second run
            # Interactive: opens the extension page in Chrome, waits for Enter, then turns it on
            ui = inst.Ui(lang="it")
            ui.interactive = True
            Path(tmp, ".env").write_text("")
            with mock.patch.object(inst.portable, "find_chrome", return_value="/opt/chrome"), \
                    mock.patch.object(inst.portable, "start_detached") as start, \
                    mock.patch("builtins.input", side_effect=["s", ""]) as asked:
                self.assertEqual(inst.setup_browser(ui), "1")
            self.assertIn(inst.portable.CHROME_STORE, start.call_args[0][0])
            self.assertIn("[S/n]", asked.call_args_list[0][0][0])  # Enter means yes

    def test_installer_refuses_a_chat_id_that_is_not_a_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, home, r = self.run_installer_copy(tmp, {"TELEGRAM_CHAT_ID": "42\nCLAUDE_BIN=/tmp/evil"})
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("must be a number", r.stderr)
            self.assertFalse(os.path.exists(os.path.join(repo, ".env")))


if __name__ == "__main__":
    unittest.main()
