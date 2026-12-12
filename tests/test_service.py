"""Tests for automations/service.py: the background services on macOS, Linux and Windows.

Every backend runs against a fake `run`, so no real launchctl, systemctl or schtasks is called, and HOME is a
temporary folder. Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "automations"))
import service  # noqa: E402
import setup_helper as helper  # noqa: E402

TASK_NS = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"


class FakeRun:
    """Records each command; answers come from a dict of command prefix -> (returncode, stdout)."""

    def __init__(self, answers=None, on_call=None):
        self.calls, self.answers, self.on_call = [], answers or {}, on_call

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if self.on_call:
            self.on_call(cmd)
        for prefix, (code, out) in self.answers.items():
            if " ".join(cmd).startswith(prefix):
                return subprocess.CompletedProcess(cmd, code, out, "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def commands(self, *words):
        return [c for c in self.calls if all(w in c for w in words)]


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.repo = Path(ROOT)
        self.home.mkdir()

    def make(self, cls, answers=None, **kw):
        self.run = FakeRun(answers, **kw)
        backend = cls(repo=self.repo, home=self.home, run=self.run, python="/opt/py/bin/python3")
        backend.logs = self.home / "logs"  # never the real logs folder of the repository
        return backend


class TestJobs(unittest.TestCase):
    def test_owner_jobs_are_the_ones_the_shell_installer_made(self):
        names = [j.name for j in service.owner_jobs()]
        self.assertEqual(names, ["bot", "night", "reflect", "review", "mailwatch", "autosave", "backup", "heartbeat"])
        self.assertEqual([j for j in service.owner_jobs() if j.at is None][0].name, "bot")

    def test_profile_minute_matches_posix_cksum(self):
        # Values of `printf ana | cksum`, so a profile keeps its minute after the move from add-profile.sh
        self.assertEqual(service.cksum(b"ana"), 3791597705)
        self.assertEqual(service.cksum(b"bea-2"), 1309042586)
        self.assertEqual(service.profile_minute("ana"), 3791597705 % 50 + 5)
        jobs = {j.name: j for j in service.profile_jobs("ana")}
        self.assertEqual(set(jobs), {"bot.ana", "night.ana", "reflect.ana"})
        self.assertEqual(jobs["night.ana"].at, (None, 23, 10))
        self.assertEqual(jobs["bot.ana"].args, ("--profile", "ana"))

    def test_backend_follows_the_platform(self):
        self.assertIsInstance(service.backend("darwin"), service.Launchd)
        self.assertIsInstance(service.backend("linux"), service.Systemd)
        self.assertIsInstance(service.backend("win32"), service.TaskScheduler)


@mock.patch("os.getuid", create=True, return_value=501)
class TestLaunchd(Case):
    def test_plists_are_byte_for_byte_what_the_old_installer_wrote(self, _):
        svc = self.make(service.Launchd, {"launchctl print": (0, "state = running")})
        path = "/a/bin:/opt/homebrew/bin:" + "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        for job in service.owner_jobs() + service.profile_jobs("ana"):
            svc.install(job, path)
            expected = self.home / "expected.plist"
            pairs = [f"LABEL={job.label}", f"REPO={self.repo}", f"PATH={path}", f"LOGDIR={svc.logs}"]
            helper.fill_plist(os.path.join(ROOT, "automations", "launchd", job.template + ".plist.template"),
                              str(expected), pairs + [f"{k}={v}" for k, v in job.fields])
            got = self.home / "Library" / "LaunchAgents" / f"{job.label}.plist"
            self.assertEqual(got.read_bytes(), expected.read_bytes(), job.name)
            plistlib.loads(got.read_bytes())
        bot = plistlib.loads((self.home / "Library/LaunchAgents/local.homebrain.bot.plist").read_bytes())
        self.assertEqual(bot["ProgramArguments"], ["/usr/bin/python3", "-I", f"{self.repo}/bot/telegram_listener.py"])
        self.assertTrue(bot["KeepAlive"])

    def test_install_lints_then_replaces_the_running_agent(self, _):
        svc = self.make(service.Launchd)
        svc.install(service.owner_jobs()[0], "/usr/bin")
        verbs = [c[:2] for c in self.run.calls]
        self.assertEqual(verbs, [["plutil", "-lint"], ["launchctl", "bootout"], ["launchctl", "bootstrap"]])
        self.assertEqual(self.run.calls[1][2], "gui/501/local.homebrain.bot")
        self.assertEqual(self.run.calls[2][2], "gui/501")

    def test_a_failed_bootstrap_is_an_error(self, _):
        svc = self.make(service.Launchd, {"launchctl bootstrap": (5, "")})
        with self.assertRaises(service.ServiceError):
            svc.install(service.owner_jobs()[0], "/usr/bin")

    def test_running_restart_remove_and_list(self, _):
        svc = self.make(service.Launchd, {"launchctl print": (0, "state = running")})
        svc.install(service.owner_jobs()[1], "/usr/bin")
        self.assertTrue(svc.running("bot"))
        svc.restart("bot")
        self.assertIn(["launchctl", "kickstart", "-k", "gui/501/local.homebrain.bot"], self.run.calls)
        self.assertEqual(svc.installed(), ["night"])
        self.assertTrue(svc.remove("night"))
        self.assertEqual(svc.installed(), [])


class TestSystemd(Case):
    def test_bot_is_a_service_that_restarts(self):
        svc = self.make(service.Systemd)
        svc.install(service.owner_jobs()[0], "/a/bin:/usr/bin")
        unit = (self.home / ".config/systemd/user/homebrain-bot.service").read_text()
        self.assertIn(f'ExecStart="/opt/py/bin/python3" "-I" "-X" "utf8" "{self.repo}/bot/telegram_listener.py"', unit)
        for line in ("Restart=always", "RestartSec=10", "UMask=0077", "WantedBy=default.target",
                     f"StandardError=append:{svc.logs}/bot.err.log", 'Environment="PATH=/a/bin:/usr/bin"'):
            self.assertIn(line, unit)
        self.assertFalse((self.home / ".config/systemd/user/homebrain-bot.timer").exists())
        self.assertIn(["systemctl", "--user", "restart", "homebrain-bot.service"], self.run.calls)

    def test_scheduled_jobs_get_a_persistent_timer(self):
        svc = self.make(service.Systemd)
        folder = self.home / ".config/systemd/user"
        for job in service.owner_jobs()[1:] + service.profile_jobs("ana")[1:]:
            svc.install(job, "/usr/bin")
        timers = {p.stem: p.read_text() for p in folder.glob("*.timer")}
        self.assertIn("OnCalendar=*-*-* 23:00:00", timers["homebrain-night"])
        self.assertIn("OnCalendar=*-*-* *:00:00", timers["homebrain-reflect"])
        self.assertIn("OnCalendar=Mon *-*-* 07:30:00", timers["homebrain-review"])
        self.assertIn("OnCalendar=*-*-* 23:10:00", timers["homebrain-night.ana"])
        self.assertTrue(all("Persistent=true" in t for t in timers.values()))
        chore = (folder / "homebrain-autosave.service").read_text()
        self.assertIn('"autosave"', chore)
        self.assertIn("Type=oneshot", chore)
        self.assertNotIn("Restart=", chore)
        self.assertIn(["systemctl", "--user", "enable", "--now", "homebrain-review.timer"], self.run.calls)

    def test_values_are_escaped_for_systemd(self):
        self.assertEqual(service.sd_quote('a "b" 50% $HOME'), '"a \\"b\\" 50%% $$HOME"')

    def test_not_available_without_a_user_manager(self):
        self.assertFalse(self.make(service.Systemd, {"systemctl --user show-environment": (1, "")}).available())
        self.assertTrue(self.make(service.Systemd).available())

        def missing(cmd, **kw):
            raise FileNotFoundError("systemctl")
        svc = service.Systemd(repo=self.repo, home=self.home, run=missing)
        self.assertFalse(svc.available())

    def test_running_remove_and_list(self):
        svc = self.make(service.Systemd, {"systemctl --user is-active": (0, "active\n")})
        svc.install(service.owner_jobs()[1], "/usr/bin")
        self.assertTrue(svc.running("bot"))
        self.assertEqual(svc.installed(), ["night"])
        self.assertTrue(svc.remove("night"))
        self.assertEqual(svc.installed(), [])
        self.assertIn(["systemctl", "--user", "disable", "--now", "homebrain-night.timer"], self.run.calls)


class TestTaskScheduler(Case):
    def parse(self, svc, job):
        return ET.fromstring(svc.task_xml(job).split("\n", 1)[1])  # without the UTF-16 declaration

    def test_bot_starts_at_logon_hidden_and_kept_alive(self):
        svc = self.make(service.TaskScheduler)
        task = self.parse(svc, service.owner_jobs()[0])
        self.assertIsNotNone(task.find(f"{TASK_NS}Triggers/{TASK_NS}LogonTrigger"))
        self.assertEqual(task.find(f"{TASK_NS}Settings/{TASK_NS}Hidden").text, "true")
        self.assertEqual(task.find(f"{TASK_NS}Settings/{TASK_NS}ExecutionTimeLimit").text, "PT0S")
        args = task.find(f"{TASK_NS}Actions/{TASK_NS}Exec/{TASK_NS}Arguments").text
        self.assertTrue(args.startswith("-I "))
        self.assertIn("service.py run bot --keep-alive bot/telegram_listener.py", args.replace("\\", "/"))

    def test_scheduled_jobs_get_calendar_triggers(self):
        svc = self.make(service.TaskScheduler)
        jobs = {j.name: j for j in service.owner_jobs() + service.profile_jobs("ana")}
        review = self.parse(svc, jobs["review"]).find(f"{TASK_NS}Triggers/{TASK_NS}CalendarTrigger")
        self.assertIsNotNone(review.find(f"{TASK_NS}ScheduleByWeek/{TASK_NS}DaysOfWeek/{TASK_NS}Monday"))
        self.assertTrue(review.find(f"{TASK_NS}StartBoundary").text.endswith("T07:30:00"))
        reflect = self.parse(svc, jobs["reflect.ana"]).find(f"{TASK_NS}Triggers/{TASK_NS}CalendarTrigger")
        self.assertEqual(reflect.find(f"{TASK_NS}Repetition/{TASK_NS}Interval").text, "PT1H")
        self.assertTrue(reflect.find(f"{TASK_NS}StartBoundary").text.endswith("T00:10:00"))
        args = self.parse(svc, jobs["autosave"]).find(f"{TASK_NS}Actions/{TASK_NS}Exec/{TASK_NS}Arguments").text
        self.assertNotIn("--keep-alive", args)
        self.assertTrue(args.endswith("automations/chores.py autosave"))

    def test_install_imports_the_xml_and_starts_the_bot(self):
        seen = []

        def read_xml(cmd):
            if "/XML" in cmd:
                seen.append(Path(cmd[cmd.index("/XML") + 1]).read_text(encoding="utf-16"))
        svc = self.make(service.TaskScheduler, on_call=read_xml)
        svc.install(service.owner_jobs()[0], "")
        self.assertIn("<LogonTrigger>", seen[0])
        create = self.run.commands("/Create")[0]
        self.assertEqual(create[:4], ["schtasks", "/Create", "/TN", "local.homebrain.bot"])
        self.assertFalse(os.path.exists(create[create.index("/XML") + 1]))  # the temporary file is gone
        self.assertEqual(self.run.calls[-1], ["schtasks", "/Run", "/TN", "local.homebrain.bot"])

    def test_running_and_list_read_schtasks_output(self):
        listing = ('"\\local.homebrain.bot","N/A","Running"\n'
                   '"\\local.homebrain.night.ana","06/12/2026 23:10:00","Ready"\n'
                   '"\\Microsoft\\Other","N/A","Ready"\n')
        svc = self.make(service.TaskScheduler, {"powershell": (0, "Running\r\n"),
                                                "schtasks /Query": (0, listing)})
        self.assertTrue(svc.running("bot"))
        self.assertIn("Get-ScheduledTask -TaskName 'local.homebrain.bot'", self.run.calls[-1][-1])
        self.assertEqual(svc.installed(), ["bot", "night.ana"])
        svc.remove("bot")
        self.assertIn(["schtasks", "/Delete", "/TN", "local.homebrain.bot", "/F"], self.run.calls)

    def test_stopping_a_bot_also_ends_its_leftover_listener(self):
        # schtasks /End kills only service.py: a listener started by an older version could survive it
        svc = self.make(service.TaskScheduler)
        svc.restart("bot")
        ps = self.run.commands("powershell")[0][-1]
        self.assertIn("Win32_Process", ps)
        self.assertIn(str(self.repo / "bot" / "telegram_listener.py").lower(), ps)
        self.assertIn("-not $c.Contains('--profile')", ps)
        self.assertEqual(self.run.calls[-1][:2], ["schtasks", "/Run"])
        svc.remove("bot.ana")
        self.assertIn("$c.EndsWith('--profile ana')", self.run.commands("powershell")[-1][-1])
        before = len(self.run.commands("powershell"))
        svc.install([j for j in service.owner_jobs() if j.name == "night"][0], "")
        self.assertEqual(len(self.run.commands("powershell")), before)  # only bots have a listener

    def test_running_does_not_read_the_localized_schtasks_status(self):
        # Italian Windows: schtasks says "In esecuzione", the ScheduledTasks State stays "Running" or "Ready"
        svc = self.make(service.TaskScheduler, {"powershell": (0, "Ready\r\n"),
                                                "schtasks /Query": (0, '"\\local.homebrain.bot","N/A","In esecuzione"')})
        self.assertFalse(svc.running("bot"))


class FakeProc:
    def __init__(self, cmd, code=3):
        self.args, self._handle, self.code = cmd, 1234, code

    def wait(self):
        return self.code


class FakeKernel32:
    """Stands in for kernel32: records the calls, so the Job Object logic runs without Windows."""

    def __init__(self):
        self.calls, self.flags = [], None

    def CreateJobObjectW(self, attrs, name):
        self.calls.append("create")
        return 77

    def SetInformationJobObject(self, job, cls, info, size):
        self.calls.append(("set", job, cls))
        self.flags = info._obj.BasicLimitInformation.LimitFlags
        return 1

    def AssignProcessToJobObject(self, job, handle):
        self.calls.append(("assign", job, handle))
        return 1


class TestKillOnCloseJob(unittest.TestCase):
    def test_the_child_goes_into_a_job_that_kills_it_with_the_parent(self):
        k = FakeKernel32()
        job = service.KillOnCloseJob(kernel32=k)
        self.assertEqual(k.flags & service.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, service.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
        self.assertEqual(k.calls[1], ("set", 77, service.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION))
        with tempfile.TemporaryDirectory() as repo:
            service.run_job("bot", False, "bot/telegram_listener.py", [], repo=repo,
                            popen=lambda cmd, **kw: FakeProc(cmd, 0), job=job)
        self.assertEqual(k.calls[-1], ("assign", 77, 1234))

    def test_a_refused_job_is_reported_and_the_task_runs_anyway(self):
        def broken():
            raise OSError("denied")
        with mock.patch.object(service.sys, "platform", "win32"), mock.patch("sys.stderr"):
            self.assertIsNone(service.child_job(make=broken))
        with mock.patch.object(service.sys, "platform", "linux"):
            self.assertIsNone(service.child_job(make=lambda: self.fail("no job object off Windows")))


@mock.patch("os.getuid", create=True, return_value=501)
class TestMigration(Case):
    """Services named before the rename (an older install ran local.second-brain-agent.bot, .bot.<profile>, .night,
    ...) move to the new names: the same job installed as local.homebrain.* / homebrain-*, the old one removed."""

    def old_plists(self, *names):
        folder = self.home / "Library" / "LaunchAgents"
        folder.mkdir(parents=True, exist_ok=True)
        for n in names:
            (folder / f"local.second-brain-agent.{n}.plist").write_text("<plist/>")
        return folder

    def test_launchd_installs_the_new_name_first_then_removes_the_old(self, _):
        folder = self.old_plists("bot", "bot.bea", "night", "unknown")
        svc = self.make(service.Launchd)
        self.assertEqual(service.migrate(svc, "/usr/bin"), ["bot", "bot.bea", "night", "unknown"])
        self.assertEqual(svc.installed(), ["bot", "bot.bea", "night"])
        self.assertEqual(sorted(p.name for p in folder.glob("local.second-brain-agent.*")), [])
        self.assertIn("--profile", (folder / "local.homebrain.bot.bea.plist").read_text())
        calls = [" ".join(c) for c in self.run.calls]
        new = calls.index("launchctl bootstrap gui/501 " + str(folder / "local.homebrain.bot.plist"))
        old = calls.index("launchctl bootout gui/501/local.second-brain-agent.bot")
        self.assertLess(new, old)  # never a moment without a bot
        self.assertEqual(service.migrate(svc, "/usr/bin"), [])  # nothing left to move

    def test_uninstall_only_removes_the_old_services(self, _):
        folder = self.old_plists("bot", "reflect.ana")
        svc = self.make(service.Launchd)
        self.assertEqual(service.migrate(svc, "", reinstall=False), ["bot", "reflect.ana"])
        self.assertEqual(list(folder.glob("*.plist")), [])
        self.assertFalse(self.run.commands("launchctl", "bootstrap"))

    def test_systemd_units_get_the_new_prefix(self, _):
        folder = self.home / ".config" / "systemd" / "user"
        folder.mkdir(parents=True)
        for f in ("second-brain-agent-bot.service", "second-brain-agent-night.service", "second-brain-agent-night.timer"):
            (folder / f).write_text("")
        svc = self.make(service.Systemd)
        service.migrate(svc, "/usr/bin")
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ["homebrain-bot.service", "homebrain-night.service", "homebrain-night.timer"])
        self.assertIn(["systemctl", "--user", "disable", "--now", "second-brain-agent-night.timer"], self.run.calls)

    def test_windows_removes_the_old_task_before_creating_the_new(self, _):
        listing = '"\\local.second-brain-agent.bot","N/A","Running"\n"\\local.homebrain.night","N/A","Ready"\n'
        svc = self.make(service.TaskScheduler, {"schtasks /Query": (0, listing)})
        self.assertEqual(service.migrate(svc, ""), ["bot"])
        calls = [" ".join(c) for c in self.run.calls]
        delete = calls.index("schtasks /Delete /TN local.second-brain-agent.bot /F")
        create = next(i for i, c in enumerate(calls) if c.startswith("schtasks /Create /TN local.homebrain.bot "))
        self.assertLess(delete, create)

    def test_job_for_names(self, _):
        self.assertEqual(service.job_for("bot").script, "bot/telegram_listener.py")
        self.assertEqual(service.job_for("night.ana").args, ("--profile", "ana"))
        self.assertEqual(service.job_for("awake").template, "awake")
        self.assertIsNone(service.job_for("bogus"))
        self.assertIsNone(service.job_for("bot.../x"))


class TestRunJob(unittest.TestCase):
    def test_runs_once_with_logs_or_again_and_again(self):
        with tempfile.TemporaryDirectory() as repo:
            calls = []

            def fake(cmd, **kw):
                calls.append((cmd, kw["cwd"]))
                kw["stderr"].write("boom\n")
                return FakeProc(cmd)
            self.assertEqual(service.run_job("night", False, "automations/night.py", ["--profile", "ana"],
                                             repo=repo, popen=fake), 3)
            self.assertEqual(calls[0][0][1:], ["-I", "-X", "utf8", str(Path(repo) / "automations/night.py"), "--profile", "ana"])
            self.assertEqual((Path(repo) / "logs" / "night.err.log").read_text(), "boom\n")

            def stop_after_two(seconds):
                if len(calls) >= 3:
                    raise KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                service.run_job("bot", True, "bot/telegram_listener.py", [], repo=repo, popen=fake, sleep=stop_after_two)
            self.assertEqual(len(calls), 3)

    def test_command_line(self):
        with mock.patch.object(service, "run_job", return_value=0) as run:
            service.main(["run", "bot", "--keep-alive", "bot/telegram_listener.py", "--profile", "ana"])
        run.assert_called_once_with("bot", True, "bot/telegram_listener.py", ["--profile", "ana"])
        with self.assertRaises(SystemExit):
            service.main(["nonsense"])


if __name__ == "__main__":
    unittest.main()


class TestTaskSchedulerUser(unittest.TestCase):
    def test_logon_trigger_names_the_current_user(self):
        # Without a UserId only an administrator may create a logon task ("Access denied", seen on Windows 11)
        with mock.patch.dict(os.environ, {"USERNAME": "ada lovelace", "USERDOMAIN": "PC"}):
            b = service.TaskScheduler(repo=Path("C:/hb"), python="C:/py/python.exe")
            job = [j for j in service.owner_jobs() if j.name == "bot"][0]
            xml = b.task_xml(job)
        self.assertIn("<LogonTrigger><Enabled>true</Enabled><UserId>PC\\ada lovelace</UserId>", xml)
        ET.fromstring(xml.split("?>", 1)[-1].strip() if xml.startswith("<?xml") else xml)
