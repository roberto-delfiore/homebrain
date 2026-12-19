"""Tests for bot/portable.py, and a check that every module imports on Linux and Windows.

The other systems are simulated: sys.platform is replaced, and the POSIX-only functions and modules a Windows
python lacks are hidden. Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import contextlib
import importlib.util
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MODULES = sorted([f"bot/{n}" for n in os.listdir(os.path.join(ROOT, "bot")) if n.endswith(".py")]
                 + [f"automations/{n}" for n in os.listdir(os.path.join(ROOT, "automations")) if n.endswith(".py")]
                 + ["hooks/guard.py", "install.py"])
POSIX_ONLY_MODULES = ("fcntl", "pwd", "grp", "resource", "termios")
POSIX_ONLY_OS = ("getuid", "killpg", "fork", "setsid", "getpgid", "geteuid")
POSIX_ONLY_SIGNALS = ("SIGKILL", "SIGHUP", "SIGALRM")


def load(rel, name=None):
    spec = importlib.util.spec_from_file_location(name or "t_" + rel.replace("/", "_")[:-3], os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


portable = load("bot/portable.py")


@contextlib.contextmanager
def pretend(platform):
    """sys.platform says `platform`; for win32 the POSIX-only parts of the standard library are missing too."""
    hidden = []
    with mock.patch.object(sys, "platform", platform), mock.patch.dict(sys.modules):
        if platform == "win32":
            for name in POSIX_ONLY_MODULES:
                sys.modules[name] = None  # import fails as on Windows
            for owner, names in ((os, POSIX_ONLY_OS), (signal, POSIX_ONLY_SIGNALS)):
                for n in names:
                    if hasattr(owner, n):
                        hidden.append((owner, n, getattr(owner, n)))
                        delattr(owner, n)
        try:
            yield
        finally:
            for owner, n, value in hidden:
                setattr(owner, n, value)


class TestImportsEverywhere(unittest.TestCase):
    def test_every_module_imports_on_linux_and_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = os.path.join(tmp, "vault")
            os.makedirs(vault)
            env = {"AGENT_ENV_DIR": tmp, "VAULT_DIR": vault, "TELEGRAM_BOT_TOKEN": "1:x", "TELEGRAM_CHAT_ID": "1"}
            for platform in ("linux", "win32"):
                for rel in MODULES:
                    with self.subTest(platform=platform, module=rel), pretend(platform), \
                            mock.patch.dict(os.environ, env), mock.patch.object(sys, "argv", [rel]):
                        load(rel, f"t_{platform}_{rel.replace('/', '_')[:-3]}")

    def test_the_pretend_helper_really_hides_posix_parts(self):
        with pretend("win32"):
            self.assertFalse(hasattr(os, "killpg"))
            with self.assertRaises(ImportError):
                import fcntl  # noqa: F401
        self.assertEqual(hasattr(os, "killpg"), os.name == "posix")


class TestPortable(unittest.TestCase):
    def test_hook_command_per_system(self):
        guard = "/repo dir/hooks/guard.py"
        with pretend("darwin"), mock.patch("os.path.exists", return_value=True):
            self.assertEqual(portable.hook_command(guard), f"/usr/bin/python3 -I -X utf8 {shlex.quote(guard)}")
        with pretend("linux"), mock.patch.object(sys, "executable", "/usr/bin/python3.12"):
            self.assertEqual(portable.hook_command(guard), "/usr/bin/python3.12 -I -X utf8 '/repo dir/hooks/guard.py'")
        with pretend("win32"), mock.patch.object(sys, "executable", "C:\\Py\\python.exe"):
            self.assertEqual(portable.hook_command("C:\\a b\\hooks\\guard.py"),
                             '"C:/Py/python.exe" -I -X utf8 "C:/a b/hooks/guard.py"')

    def test_hook_settings_cover_every_tool_and_need_no_shell_on_windows(self):
        with pretend("darwin"), mock.patch("os.path.exists", return_value=True):
            mac = json.loads(portable.hook_settings("/repo/hooks/guard.py", 60))["hooks"]["PreToolUse"][0]
        self.assertEqual(mac["matcher"], "*")  # the Bash and PowerShell tools, edits and MCP tools alike
        self.assertEqual(mac["hooks"], [{"type": "command", "timeout": 60,
                                         "command": "/usr/bin/python3 -I -X utf8 /repo/hooks/guard.py"}])
        with pretend("win32"), mock.patch.object(sys, "executable", "C:\\Program Files\\Py\\python.exe"):
            win = json.loads(portable.hook_settings("C:\\a b\\hooks\\guard.py", 300))["hooks"]["PreToolUse"][0]
        self.assertEqual(win["matcher"], "*")
        hook = win["hooks"][0]
        # exec form: python.exe started directly, no bash and no PowerShell quoting; a failing hook blocks the call
        self.assertEqual(hook["command"], "C:\\Program Files\\Py\\python.exe")
        self.assertEqual(hook["args"], ["-I", "-X", "utf8", "C:\\a b\\hooks\\guard.py"])
        self.assertEqual(hook["onFailure"], "block")
        self.assertEqual(hook["timeout"], 300)
        self.assertNotIn("shell", hook)

    def test_process_groups_and_stopping_them(self):
        with pretend("win32"):
            self.assertEqual(portable.new_group(), {"creationflags": 0x200})
            with mock.patch.object(portable.subprocess, "run") as run:
                portable.kill_tree(mock.Mock(pid=42), hard=True)
            self.assertEqual(run.call_args[0][0], ["taskkill", "/T", "/F", "/PID", "42"])
        with pretend("linux"):
            self.assertEqual(portable.new_group(), {"start_new_session": True})
            with mock.patch("os.killpg", create=True) as killpg:
                portable.kill_tree(mock.Mock(pid=42))
                portable.kill_tree(mock.Mock(pid=42), hard=True)
            self.assertEqual([c[0] for c in killpg.call_args_list], [(42, signal.SIGTERM), (42, signal.SIGKILL)])
        with pretend("linux"), mock.patch("os.killpg", create=True, side_effect=ProcessLookupError):
            portable.kill_tree(mock.Mock(pid=42))  # already gone: no error

    def test_find_claude_and_tools(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(portable.find_claude("/x/claude"), "/x/claude")
            local = Path(home, ".local", "bin")
            local.mkdir(parents=True)
            (local / "claude").write_text("#!/bin/sh\n")
            (local / "claude").chmod(0o755)
            with pretend("linux"), mock.patch.dict(os.environ, {"PATH": "/nowhere", "HOME": home}):
                self.assertEqual(portable.find_claude(""), str(local / "claude"))
                self.assertEqual(portable.tool(str(local), "claude"), str(local / "claude"))
                self.assertEqual(portable.tool("", "no-such-tool"), "")

    def test_git_bash_for_claude_code_on_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            bash = Path(tmp, "Programs", "Git", "bin", "bash.exe")
            bash.parent.mkdir(parents=True)
            bash.write_text("")
            with pretend("win32"), mock.patch("shutil.which", return_value=None), \
                    mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp, "PROGRAMFILES": "/none", "PROGRAMFILES(X86)": "",
                                                 "PROGRAMW6432": ""}):
                self.assertEqual(portable.find_git_bash(), os.path.normpath(str(bash)))
                self.assertEqual(portable.find_git_bash(str(bash)), os.path.normpath(str(bash)))
            wsl = Path(tmp, "System32", "bash.exe")
            wsl.parent.mkdir()
            wsl.write_text("")
            with pretend("win32"), mock.patch("shutil.which", return_value=None), \
                    mock.patch.dict(os.environ, {"LOCALAPPDATA": "", "PROGRAMFILES": "", "PROGRAMFILES(X86)": "",
                                                 "PROGRAMW6432": ""}):
                self.assertEqual(portable.find_git_bash(str(wsl)), "")  # WSL's bash is not Git Bash

    def test_defaults_and_path(self):
        with pretend("darwin"):
            self.assertEqual(portable.default_toolbin(), "/opt/homebrew/bin")
        with pretend("linux"):
            self.assertEqual(portable.default_toolbin(), "")
        self.assertEqual(portable.path_with("/a", "/b"), "/a" + os.pathsep + "/b")
        self.assertEqual(portable.path_with("", "/b"), "/b")


class TestChrome(unittest.TestCase):
    browser = load("bot/browser.py")

    def test_find_and_open_chrome_per_system(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp, "Google", "Chrome", "Application", "chrome.exe")
            exe.parent.mkdir(parents=True)
            exe.write_text("")
            with pretend("win32"), mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp, "PROGRAMFILES": "",
                                                                "PROGRAMFILES(X86)": ""}):
                self.assertEqual(portable.find_chrome(), str(exe))
                self.assertEqual(portable.chrome_command(str(exe), "https://x"),
                                 [str(exe), "--profile-directory=Default", "https://x"])
        with pretend("darwin"):
            self.assertEqual(portable.chrome_command("/Applications/Google Chrome.app"),
                             ["open", "-a", "/Applications/Google Chrome.app", "--args", "--profile-directory=Default"])
        with pretend("linux"), mock.patch("shutil.which", lambda n, **k: "/usr/bin/chromium" if n == "chromium" else None):
            self.assertEqual(portable.find_chrome(), "/usr/bin/chromium")
        with pretend("linux"), mock.patch("shutil.which", return_value=None):
            self.assertEqual(portable.find_chrome(), "")
            self.assertEqual(portable.chrome_command("")[0], "google-chrome")

    def test_windows_chrome_leaves_the_job_of_the_bot_when_it_may(self):
        seen = []

        def popen(cmd, **kw):
            seen.append(kw["creationflags"])
            if len(seen) == 1:
                raise PermissionError("breakaway not allowed")
        with pretend("win32"):
            portable.start_detached(["chrome.exe"], popen)
        self.assertTrue(seen[0] & portable.BREAKAWAY)
        self.assertFalse(seen[1] & portable.BREAKAWAY)

    def test_open_starts_chrome_only_when_closed_and_close_only_what_it_opened(self):
        b = self.browser
        started, ran = [], []
        state = {"running": False}

        def run(cmd, **kw):
            ran.append(cmd)
            return subprocess.CompletedProcess(cmd, 0 if state["running"] else 1, "", "")
        with tempfile.TemporaryDirectory() as tmp, pretend("linux"), \
                mock.patch.object(b, "MARKER", os.path.join(tmp, "opened")), \
                mock.patch.object(b.portable, "find_chrome", return_value="/usr/bin/google-chrome"), \
                mock.patch.object(b.portable, "start_detached", lambda cmd, popen: started.append(cmd)), \
                mock.patch("sys.stdout"):
            self.assertEqual(b.main(["close"], run=run), 0)  # nothing opened by us: nothing closed
            self.assertFalse([c for c in ran if c[0] == "pkill"])
            state["running"] = True
            b.main(["open"], run=run, wait=0)  # the person's own Chrome is open: left alone
            self.assertEqual(started, [])
            self.assertFalse(os.path.exists(b.MARKER))
            state["running"] = False
            b.main(["open"], run=run, wait=0)
            self.assertEqual(started[0][:2], ["/usr/bin/google-chrome", "--profile-directory=Default"])
            self.assertTrue(os.path.exists(b.MARKER))
            b.main(["close"], run=run)
            self.assertIn(["pkill", "-TERM", "-x", "chrome"], ran)
            self.assertFalse(os.path.exists(b.MARKER))
            with mock.patch.object(b.portable, "find_chrome", return_value=""):
                self.assertEqual(b.main(["open"], run=run), 1)

    def test_front_brings_chrome_forward_on_a_mac_only(self):
        b, ran = self.browser, []
        run = lambda cmd, **kw: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", "")
        with mock.patch.object(b.portable, "find_chrome", return_value="Google Chrome"), mock.patch("sys.stdout"):
            with pretend("darwin"):
                self.assertEqual(b.main(["front"], run=run), 0)
            with pretend("linux"):
                self.assertEqual(b.main(["front"], run=run), 1)
        self.assertEqual(ran, [["osascript", "-e", 'tell application "Google Chrome" to activate']])

    def test_windows_and_mac_check_and_quit_chrome_their_way(self):
        b, ran = self.browser, []
        run = lambda cmd, **kw: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0, "chrome.exe  1234 Console", "")
        with pretend("win32"):
            self.assertTrue(b.running(run))
            b.quit_chrome(run)
        with pretend("darwin"):
            b.quit_chrome(run)
        self.assertEqual(ran[1], ["taskkill", "/IM", "chrome.exe"])
        self.assertEqual(ran[2], ["osascript", "-e", 'quit app "Google Chrome"'])


class TestVoiceEverywhere(unittest.TestCase):
    voice = load("bot/voice.py")

    def test_windows_speaks_through_powershell_with_values_outside_the_script(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp, pretend("win32"):
            out = self.voice.synthesize("Ciao", "Microsoft Elsa Desktop/1.2", tmp + "/v.aiff", tmp,
                                        run=lambda cmd, **k: calls.append((cmd, k)))
        cmd, kw = calls[0]
        self.assertEqual(cmd[0], "powershell")
        self.assertNotIn("Elsa", cmd[-1])
        self.assertEqual((kw["env"]["TTS_NAME"], kw["env"]["TTS_RATE"]), ("Microsoft Elsa Desktop", "-2"))
        self.assertTrue(out.endswith("v.wav"))

    def test_linux_uses_espeak_and_lists_its_languages(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp, pretend("linux"):
            out = self.voice.synthesize("Hi", "it/1.25", tmp + "/v.aiff", tmp, run=lambda cmd, **k: calls.append(cmd))
            listing = "Pty Language       Age/Gender VoiceName          File\n 5  it              --/M      Italian   roa/it\n"
            run = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=listing, stderr="")
            self.assertEqual(self.voice.say_voices(run), [("it", "it")])
        self.assertIn("-w", calls[0])
        self.assertEqual(calls[0][calls[0].index("-v") + 1], "it")
        self.assertEqual(calls[0][calls[0].index("-s") + 1], str(int(175 / 1.25)))
        self.assertTrue(out.endswith("v.wav"))

    def test_windows_voice_list(self):
        listing = "Microsoft Zira Desktop|en-US\nMicrosoft Elsa Desktop|it-IT\n"
        run = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=listing, stderr="")
        with pretend("win32"), mock.patch("shutil.which", return_value=None):
            self.assertEqual(self.voice.say_voices(run),
                             [("Microsoft Zira Desktop", "en_US"), ("Microsoft Elsa Desktop", "it_IT")])

    def test_no_voice_program_means_an_empty_list(self):
        def missing(*a, **k):
            raise FileNotFoundError("espeak-ng")
        with pretend("linux"):
            self.assertEqual(self.voice.say_voices(missing), [])


if __name__ == "__main__":
    unittest.main()
