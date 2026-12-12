#!/usr/bin/env python3
"""Background services: the bot that always runs and the jobs that run at set times. Standard library only.

One list of jobs, three ways to run them, picked by the system:

    macOS    launchd LaunchAgents in ~/Library/LaunchAgents, from the templates in automations/launchd
    Linux    systemd user units and timers in ~/.config/systemd/user
    Windows  Task Scheduler tasks, created with schtasks from a generated XML file

Every backend takes a `run` function (subprocess.run by default), so the tests drive them with a fake and never
touch the real launchctl, systemctl or schtasks.

    service.py run LOG [--keep-alive] SCRIPT [ARGS...]
        used by the Windows tasks: runs SCRIPT with this python, appends its output to logs/LOG.out.log and
        logs/LOG.err.log, and with --keep-alive starts it again ten seconds after it exits (like launchd KeepAlive)
"""
import csv
import io
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple, Optional, Tuple
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parent.parent
PREFIX = "local.homebrain"  # launchd labels and Windows task names; systemd units are homebrain-<name>
UNIT_PREFIX = "homebrain-"
# Migration only: the names of the services before the project was called homebrain. install.py finds them,
# installs the same jobs under the new names and removes the old ones (see migrate below).
LEGACY_PREFIX = "local.second-brain-agent"
LEGACY_UNIT_PREFIX = "second-brain-agent-"
CREATE_NO_WINDOW = 0x08000000  # subprocess.CREATE_NO_WINDOW, which exists only on Windows
RESTART_WAIT = 10  # seconds between two starts of a job that keeps running, as ThrottleInterval in the plists


class ServiceError(Exception):
    pass


class Job(NamedTuple):
    name: str  # label suffix: bot, night, autosave, bot.ana ...
    script: str  # relative to the repository
    args: Tuple[str, ...]
    at: Optional[Tuple[Optional[int], Optional[int], int]]  # (weekday 0=Sunday, hour, minute); None: always on
    template: str  # launchd template, automations/launchd/<template>.plist.template
    fields: Tuple[Tuple[str, str], ...]  # extra template placeholders
    log: str  # logs/<log>.out.log and .err.log
    what: str  # one line for the installer

    @property
    def label(self):
        return f"{PREFIX}.{self.name}"


def owner_jobs():
    chores = [("autosave", 23, 30, "commits your vault every night (and pushes if it has a remote)"),
              ("backup", 23, 45, "copies your vault to BACKUP_DIR at 23:45 (skipped while BACKUP_DIR is empty in .env)"),
              ("heartbeat", 19, 0, "tells you at 19:00 about today's deadlines that are still open")]
    return [
        Job("bot", "bot/telegram_listener.py", (), None, "bot", (), "bot",
            "the bot is running and will start again at every login"),
        Job("night", "automations/night.py", (), (None, 23, 0), "night", (), "night",
            "memory tidy-up scheduled every night at 23:00 (diary, commitments, notes)"),
        Job("reflect", "automations/reflect.py", (), (None, None, 0), "reflect", (), "reflect",
            "reflection heartbeat every hour from 8 to 23 (skips when idle, REFLECT=off in .env stops it)"),
        Job("review", "automations/review.py", (), (1, 7, 30), "review", (), "review",
            "weekly self-review on Monday at 07:30 (REVIEW=off in .env stops it)"),
        Job("mailwatch", "automations/mailwatch.py", (), (None, None, 20), "mailwatch", (), "mailwatch",
            "mail watch every hour from 8 to 22, only when it is on (MAIL_WATCH=on in .env or /mail on)"),
    ] + [Job(c, "automations/chores.py", (c,), (None, h, m), "chores",
             (("COMMAND", c), ("HOUR", str(h)), ("MINUTE", str(m))), f"chores-{c}", what)
         for c, h, m, what in chores]


def awake_job():
    """macOS only: caffeinate -s as a LaunchAgent, so the Mac does not sleep while on power (install.py offers it)."""
    return Job("awake", "", (), None, "awake", (), "awake", "the Mac stays awake while it is on power (caffeinate)")


def cksum(data):
    """POSIX cksum of bytes, the number the shell installer used to spread profile jobs over the hour."""
    def step(crc, byte):
        crc ^= byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) if crc & 0x80000000 else crc << 1
        return crc & 0xFFFFFFFF
    crc = 0
    for b in data:
        crc = step(crc, b)
    n = len(data)
    while n:
        crc, n = step(crc, n & 0xFF), n >> 8
    return ~crc & 0xFFFFFFFF


def profile_minute(name):
    # Each profile gets its own minute between 5 and 54, so their jobs do not all start together
    return cksum(name.encode()) % 50 + 5


def profile_jobs(name):
    minute = profile_minute(name)
    p = (("PROFILE", name),)
    return [
        Job(f"bot.{name}", "bot/telegram_listener.py", ("--profile", name), None, "profile-bot", p, f"bot.{name}",
            f"the bot of {name} is running and will start again at every login"),
        Job(f"night.{name}", "automations/night.py", ("--profile", name), (None, 23, minute), "profile-night",
            p + (("MINUTE", str(minute)),), f"night.{name}",
            f"memory tidy-up of {name} scheduled every night at 23:{minute:02d}"),
        Job(f"reflect.{name}", "automations/reflect.py", ("--profile", name), (None, None, minute),
            "profile-reflect", p + (("MINUTE", str(minute)),), f"reflect.{name}",
            f"reflection heartbeat of {name} every hour at minute {minute} (REFLECT=off in .env.{name} stops it)"),
    ]


def fill_template(template, out, values):
    """Fills the __KEY__ placeholders of a launchd template, escaping values for XML."""
    text = Path(template).read_text()
    for key, value in values.items():
        text = text.replace(f"__{key}__", escape(value))
    left = sorted(set(re.findall(r"__([A-Z_]+)__", text)))
    if left:
        raise SystemExit("template placeholders not filled: " + ", ".join(left))
    Path(out).write_text(text)


class Backend:
    """Common part: where the repository and logs are, and how commands run."""
    kind = ""

    def __init__(self, repo=REPO, home=None, run=subprocess.run, python=None, legacy=False):
        self.legacy_names = legacy
        self.prefix = LEGACY_PREFIX if legacy else PREFIX
        self.unit_prefix = LEGACY_UNIT_PREFIX if legacy else UNIT_PREFIX
        self.repo = Path(repo)
        self.home = Path(home) if home else Path.home()
        self.logs = self.repo / "logs"
        self._run = run
        self.python = python or sys.executable

    def legacy(self):
        """The same backend, looking at the services with the names of before the rename."""
        return type(self)(repo=self.repo, home=self.home, run=self._run, python=self.python, legacy=True)

    def replace_legacy(self, old, name, job, path):
        """Moves one job from its old name to the new one: the new service first, so a bot is never missing."""
        self.install(job, path)
        old.remove(name)

    def run(self, *cmd, check=False):
        r = self._run(list(cmd), capture_output=True, text=True)
        if check and r.returncode:
            raise ServiceError(f"{' '.join(cmd[:3])} failed: {(r.stderr or r.stdout or '').strip()[-300:]}")
        return r

    def available(self):
        return True

    def prepare(self):
        self.logs.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(self.logs, 0o700)

    def install_all(self, jobs, path):
        self.prepare()
        for job in jobs:
            self.install(job, path)
            if job.at is None and not self.wait_running(job.name):
                raise ServiceError(f"{job.name} did not start. Look at {self.logs / (job.log + '.err.log')}")

    def wait_running(self, name, seconds=2):
        time.sleep(seconds)
        return self.running(name)


class Launchd(Backend):
    """macOS. The same plists and labels as the shell installer wrote, so an existing install is unchanged."""
    kind = "launchd"  # the interpreter is /usr/bin/python3, written in the templates

    @property
    def folder(self):
        return self.home / "Library" / "LaunchAgents"

    def target(self, name=""):
        uid = os.getuid()  # only called on macOS
        return f"gui/{uid}/{self.prefix}.{name}" if name else f"gui/{uid}"

    def plist(self, name):
        return self.folder / f"{self.prefix}.{name}.plist"

    def install(self, job, path):
        self.folder.mkdir(parents=True, exist_ok=True)
        out = self.plist(job.name)
        values = {"LABEL": job.label, "REPO": str(self.repo), "PATH": path, "LOGDIR": str(self.logs)}
        values.update(job.fields)
        fill_template(self.repo / "automations" / "launchd" / f"{job.template}.plist.template", out, values)
        self.run("plutil", "-lint", str(out), check=True)
        self.run("launchctl", "bootout", self.target(job.name))
        self.run("launchctl", "bootstrap", self.target(), str(out), check=True)

    def running(self, name):
        return "state = running" in (self.run("launchctl", "print", self.target(name)).stdout or "")

    def restart(self, name):
        self.run("launchctl", "kickstart", "-k", self.target(name), check=True)

    def remove(self, name):
        stopped = self.run("launchctl", "bootout", self.target(name)).returncode == 0
        if self.plist(name).exists():
            self.plist(name).unlink()
            return True
        return stopped

    def installed(self):
        return sorted(p.name[len(self.prefix) + 1:-len(".plist")] for p in self.folder.glob(f"{self.prefix}.*.plist"))


def sd_quote(value):
    """A value for a systemd unit file: quoted, with % and $ doubled so systemd does not expand them."""
    value = value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{value}"'


def on_calendar(at):
    weekday, hour, minute = at
    day = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][weekday] + " " if weekday is not None else ""
    return f"{day}*-*-* {'*' if hour is None else f'{hour:02d}'}:{minute:02d}:00"


class Systemd(Backend):
    """Linux: a user service for each job, plus a timer for the ones that run at set times."""
    kind = "systemd"

    @property
    def folder(self):
        return self.home / ".config" / "systemd" / "user"

    def unit(self, name):
        return f"{self.unit_prefix}{name}"

    def available(self):
        try:
            return self.run("systemctl", "--user", "show-environment").returncode == 0
        except OSError:
            return False

    def service_text(self, job, path):
        cmd = " ".join(sd_quote(a) for a in [self.python, "-I", "-X", "utf8", str(self.repo / job.script), *job.args])
        always = job.at is None
        lines = ["[Unit]", f"Description=homebrain {job.name}", "",
                 "[Service]", f"Type={'simple' if always else 'oneshot'}", f"WorkingDirectory={self.repo}",
                 f"ExecStart={cmd}", f"Environment={sd_quote('PATH=' + path)} \"LANG=C.UTF-8\"", "UMask=0077",
                 f"StandardOutput=append:{self.logs / (job.log + '.out.log')}",
                 f"StandardError=append:{self.logs / (job.log + '.err.log')}"]
        if always:
            lines += ["Restart=always", f"RestartSec={RESTART_WAIT}", "", "[Install]", "WantedBy=default.target"]
        return "\n".join(lines) + "\n"

    def timer_text(self, job):
        # Persistent: a time missed while the computer was off or asleep runs at the next start, as with launchd
        return "\n".join(["[Unit]", f"Description=homebrain {job.name} timer", "", "[Timer]",
                          f"OnCalendar={on_calendar(job.at)}", "Persistent=true", "", "[Install]",
                          "WantedBy=timers.target"]) + "\n"

    def install(self, job, path):
        self.folder.mkdir(parents=True, exist_ok=True)
        unit = self.unit(job.name)
        (self.folder / f"{unit}.service").write_text(self.service_text(job, path))
        if job.at is not None:
            (self.folder / f"{unit}.timer").write_text(self.timer_text(job))
        self.run("systemctl", "--user", "daemon-reload", check=True)
        if job.at is None:
            self.run("systemctl", "--user", "enable", f"{unit}.service", check=True)
            self.run("systemctl", "--user", "restart", f"{unit}.service", check=True)
        else:
            self.run("systemctl", "--user", "enable", "--now", f"{unit}.timer", check=True)

    def running(self, name):
        r = self.run("systemctl", "--user", "is-active", f"{self.unit(name)}.service")
        return (r.stdout or "").strip() == "active"

    def restart(self, name):
        self.run("systemctl", "--user", "restart", f"{self.unit(name)}.service", check=True)

    def remove(self, name):
        unit, found = self.unit(name), False
        for kind in ("timer", "service"):
            self.run("systemctl", "--user", "disable", "--now", f"{unit}.{kind}")
            f = self.folder / f"{unit}.{kind}"
            if f.exists():
                f.unlink()
                found = True
        self.run("systemctl", "--user", "daemon-reload")
        return found

    def installed(self):
        start = len(self.unit_prefix)
        return sorted(p.stem[start:] for p in self.folder.glob(f"{self.unit_prefix}*.service"))


class TaskScheduler(Backend):
    """Windows: one task per job, started hidden with pythonw through `service.py run`, which also keeps the logs
    and restarts the bot when it exits."""
    kind = "schtasks"

    @property
    def pythonw(self):
        w = Path(self.python).with_name("pythonw.exe")
        return str(w) if w.exists() else self.python

    @property
    def user(self):
        # DOMAIN\name of whoever runs the installer: the tasks start at their logon, with their rights
        name = os.environ.get("USERNAME") or os.environ.get("USER", "")
        domain = os.environ.get("USERDOMAIN", "")
        return f"{domain}\\{name}" if domain else name

    def task(self, name):
        return f"{self.prefix}.{name}"

    def task_xml(self, job):
        args = [str(self.repo / "automations" / "service.py"), "run", job.log]
        args += (["--keep-alive"] if job.at is None else []) + [job.script, *job.args]
        arguments = "-I -X utf8 " + subprocess.list2cmdline(args)
        if job.at is None:
            # Without a UserId the trigger means "any user logs on", which only an administrator may create
            trigger = f"<LogonTrigger><Enabled>true</Enabled><UserId>{escape(self.user)}</UserId></LogonTrigger>"
        else:
            weekday, hour, minute = job.at
            start = f"<StartBoundary>2026-01-05T{hour or 0:02d}:{minute:02d}:00</StartBoundary>"
            if weekday is not None:
                day = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"][weekday]
                when = f"<ScheduleByWeek><WeeksInterval>1</WeeksInterval><DaysOfWeek><{day}/></DaysOfWeek></ScheduleByWeek>"
            else:
                when = "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>"
            repeat = "<Repetition><Interval>PT1H</Interval><Duration>P1D</Duration></Repetition>" if hour is None else ""
            trigger = f"<CalendarTrigger>{repeat}{start}{when}</CalendarTrigger>"
        return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>homebrain {escape(job.name)}</Description></RegistrationInfo>
  <Triggers>{trigger}</Triggers>
  <Principals><Principal id="Author"><UserId>{escape(self.user)}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Hidden>true</Hidden>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(self.pythonw)}</Command>
      <Arguments>{escape(arguments)}</Arguments>
      <WorkingDirectory>{escape(str(self.repo))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""

    def end_leftovers(self, name):
        """Ends listeners of this repository left running by an older version of `service.py run` (schtasks /End
        stops only the task's own process): two listeners on one token steal each other's messages. Only for the
        bot jobs, and only the one of that person: "bot" has no --profile, "bot.ana" ends with --profile ana."""
        if name != "bot" and not name.startswith("bot."):
            return
        path = str(self.repo / "bot" / "telegram_listener.py").lower().replace("'", "''")
        tail = f"--profile {name[4:]}" if name.startswith("bot.") else ""
        test = f"$c.EndsWith('{tail}')" if tail else "-not $c.Contains('--profile')"
        self.run("powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%'\" | Where-Object { "
                 f"$c = \"$($_.CommandLine)\".ToLower().Trim(' \"'); $c.Contains('{path}') -and ({test}) }} | "
                 "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")

    def stop(self, name):
        self.run("schtasks", "/End", "/TN", self.task(name))
        self.end_leftovers(name)

    def install(self, job, path):
        fd, xml = tempfile.mkstemp(suffix=".xml")
        try:
            with os.fdopen(fd, "w", encoding="utf-16") as f:
                f.write(self.task_xml(job))
            self.stop(job.name)
            self.run("schtasks", "/Create", "/TN", self.task(job.name), "/XML", xml, "/F", check=True)
        finally:
            os.remove(xml)
        if job.at is None:
            self.run("schtasks", "/Run", "/TN", self.task(job.name), check=True)

    def running(self, name):
        # schtasks prints the status in the system language ("In esecuzione" on Italian Windows): ask the
        # ScheduledTasks module instead, whose State is an enum name that is the same everywhere
        r = self.run("powershell", "-NoProfile", "-NonInteractive", "-Command",
                     f"(Get-ScheduledTask -TaskName '{self.task(name)}').State")
        return r.returncode == 0 and (r.stdout or "").strip() == "Running"

    def wait_running(self, name, seconds=15):
        # pythonw starts slowly on a cold Windows: look again every second instead of once after a pause
        for _ in range(seconds):
            time.sleep(1)
            if self.running(name):
                return True
        return False

    def restart(self, name):
        self.stop(name)
        self.run("schtasks", "/Run", "/TN", self.task(name), check=True)

    def remove(self, name):
        self.stop(name)
        return self.run("schtasks", "/Delete", "/TN", self.task(name), "/F").returncode == 0

    def installed(self):
        out = self.run("schtasks", "/Query", "/FO", "CSV", "/NH").stdout or ""
        names = {row[0].lstrip("\\") for row in csv.reader(io.StringIO(out)) if row}
        return sorted(n[len(self.prefix) + 1:] for n in names if n.startswith(self.prefix + "."))

    def replace_legacy(self, old, name, job, path):
        # The old task first: stopping it also ends its listener, which the new task's cleanup would not tell
        # apart from the new one
        old.remove(name)
        self.install(job, path)


def job_for(name):
    """The Job behind a service name: bot, night, ..., awake, or a profile's bot.ana, night.ana, reflect.ana."""
    jobs = {j.name: j for j in owner_jobs() + [awake_job()]}
    if name in jobs:
        return jobs[name]
    profile = name.partition(".")[2]
    if profile and re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", profile):
        return next((j for j in profile_jobs(profile) if j.name == name), None)
    return None


def migrate(svc, path, reinstall=True):
    """Services with the names of before the rename (local.second-brain-agent.*, second-brain-agent-*) become
    local.homebrain.* and homebrain-*: each job is installed under the new name and the old service removed.
    .env, the logs and the vault are not touched. With reinstall=False (uninstall) the old ones are only removed.
    Returns the names moved."""
    old = svc.legacy()
    names = old.installed()
    for name in names:
        job = job_for(name)
        if reinstall and job:
            svc.replace_legacy(old, name, job, path)
        else:
            old.remove(name)
    return names


def backend(platform=None, **kw):
    platform = platform or sys.platform
    if platform == "darwin":
        return Launchd(**kw)
    if platform == "win32":
        return TaskScheduler(**kw)
    return Systemd(**kw)


JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x800  # a program started on purpose to outlive the bot (Chrome) may leave the job
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9  # the JOBOBJECTINFOCLASS value for SetInformationJobObject


def windows_kernel32():
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)  # only exists on Windows
    k.CreateJobObjectW.restype = ctypes.c_void_p  # a handle: the default int would cut it on 64 bit
    k.CreateJobObjectW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p)
    k.SetInformationJobObject.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
    k.AssignProcessToJobObject.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    return k


class KillOnCloseJob:
    """Windows Job Object with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE. Only this process holds its handle, so when this
    process ends, however it ends (schtasks /End kills it outright), Windows kills every process in the job. The
    child put in it can no longer outlive the task and poll Telegram next to the new one."""

    def __init__(self, kernel32=None):
        import ctypes
        c = ctypes

        class Basic(c.Structure):
            _fields_ = [("PerProcessUserTimeLimit", c.c_int64), ("PerJobUserTimeLimit", c.c_int64),
                        ("LimitFlags", c.c_uint32), ("MinimumWorkingSetSize", c.c_size_t),
                        ("MaximumWorkingSetSize", c.c_size_t), ("ActiveProcessLimit", c.c_uint32),
                        ("Affinity", c.c_size_t), ("PriorityClass", c.c_uint32), ("SchedulingClass", c.c_uint32)]

        class Extended(c.Structure):
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", c.c_uint64 * 6),
                        ("ProcessMemoryLimit", c.c_size_t), ("JobMemoryLimit", c.c_size_t),
                        ("PeakProcessMemoryUsed", c.c_size_t), ("PeakJobMemoryUsed", c.c_size_t)]
        self.k = kernel32 or windows_kernel32()
        self.handle = self.k.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError("CreateJobObject failed")
        info = Extended()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK
        if not self.k.SetInformationJobObject(self.handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, c.byref(info),
                                              c.sizeof(info)):
            raise OSError("SetInformationJobObject failed")

    def assign(self, proc):
        if not self.k.AssignProcessToJobObject(self.handle, int(proc._handle)):  # Popen's process handle
            raise OSError("AssignProcessToJobObject failed")


def child_job(make=KillOnCloseJob):
    """The job for the children of a Windows task, or None elsewhere or when Windows refuses (the leftover cleanup
    in TaskScheduler still covers that case)."""
    if sys.platform != "win32":
        return None
    try:
        return make()
    except (OSError, AttributeError, ValueError) as e:
        print(f"no job object, a stopped task may leave its child running: {e}", file=sys.stderr, flush=True)
        return None


def run_job(log, keep_alive, script, args, repo=REPO, popen=subprocess.Popen, sleep=time.sleep, job=None):
    """Body of a Windows task: run the script with its output in logs/, again and again with --keep-alive."""
    logs = Path(repo) / "logs"
    logs.mkdir(exist_ok=True)
    flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
    job = job or child_job()
    while True:
        with open(logs / f"{log}.out.log", "a") as out, open(logs / f"{log}.err.log", "a") as err:
            p = popen([sys.executable, "-I", "-X", "utf8", str(Path(repo) / script), *args], cwd=str(repo),
                      stdout=out, stderr=err, stdin=subprocess.DEVNULL, creationflags=flags)
            if job:
                try:
                    job.assign(p)
                except OSError as e:
                    err.write(f"could not tie the child to this task: {e}\n")
            code = p.wait()
        if not keep_alive:
            return code
        sleep(RESTART_WAIT)


def main(argv):
    if len(argv) >= 3 and argv[0] == "run":
        keep = argv[2] == "--keep-alive"
        rest = argv[3:] if keep else argv[2:]
        if not rest:
            raise SystemExit(__doc__)
        return run_job(argv[1], keep, rest[0], rest[1:])
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
