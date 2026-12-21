"""What differs between macOS, Linux and Windows, in one place. Standard library only.

The rest of the code asks this module instead of testing the platform itself. Every function reads sys.platform
when it is called, so a test can pretend to be another system.
"""
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
from pathlib import Path

CREATE_NEW_PROCESS_GROUP = 0x200  # subprocess.CREATE_NEW_PROCESS_GROUP, which exists only on Windows


def windows():
    return sys.platform == "win32"


def macos():
    return sys.platform == "darwin"


def python_cmd():
    """The interpreter for the scripts this project starts (the guard hook, a syntax check). On macOS the system
    python3, the same one the LaunchAgents use; elsewhere the interpreter running now."""
    if macos() and os.path.exists("/usr/bin/python3"):
        return "/usr/bin/python3"
    return sys.executable or "python3"


def hook_command(script):
    """Command line for a Claude Code hook that runs a python script of this project, isolated with -I."""
    if windows():  # forward slashes and double quotes read the same in cmd.exe and in Git Bash
        return '"%s" -I -X utf8 "%s"' % (python_cmd().replace("\\", "/"), str(script).replace("\\", "/"))
    return f"{shlex.quote(python_cmd())} -I -X utf8 {shlex.quote(script)}"


def hook_settings(script, timeout):
    """The --settings JSON that runs a python script of this project before every tool call (the guard).

    The matcher is "*": every tool, so the Bash tool, the PowerShell tool (Windows), file edits and MCP tools alike.
    On Windows the hook runs in exec form, python.exe with its arguments and no shell, so it works the same with or
    without Git Bash; and a hook that fails or times out blocks the call instead of letting it through."""
    if windows():
        hook = {"type": "command", "command": python_cmd(), "args": ["-I", "-X", "utf8", str(script)],
                "onFailure": "block", "timeout": timeout}
    else:
        hook = {"type": "command", "command": hook_command(script), "timeout": timeout}
    return json.dumps({"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [hook]}]}})


def without_owner_notes(settings, vault):
    """The same --settings JSON for a run of a profile: Claude Code does not load the owner's notes into it.

    A profile's folder is inside the vault, so Claude Code adds the vault's CLAUDE.md, the owner's own
    ~/.claude/CLAUDE.md and the index of the owner's auto memory to every session of the profile: text about somebody
    else, ~7.5k tokens each time (seen 2026-12-21). The profile's own CLAUDE.md is still loaded."""
    d = json.loads(settings or "{}")
    files = [os.path.join(os.path.expanduser("~"), ".claude", "CLAUDE.md")]
    for root in dict.fromkeys((os.path.abspath(vault), os.path.realpath(vault))):
        files += [os.path.join(root, *f) for f in (("CLAUDE.md",), ("CLAUDE.local.md",), (".claude", "CLAUDE.md"))]
    d["claudeMdExcludes"] = [f.replace("\\", "/") for f in files]
    d["autoMemoryEnabled"] = False
    return json.dumps(d)


def new_group():
    """Popen options that start a child in its own process group, so kill_tree reaches its children too."""
    if windows():
        return {"creationflags": CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def kill_tree(proc, hard=False):
    """Stops a process started with new_group() and everything it started (MCP servers, the approval hook)."""
    try:
        if windows():
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=30)
        else:
            os.killpg(proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
    except (OSError, subprocess.SubprocessError):
        pass


def pid_alive(pid):
    """True while the process exists. On Windows os.kill(pid, 0) would end it, so ask the system instead."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if windows():
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def find_program(name, *extra_dirs):
    """Full path of a program on PATH or in one of extra_dirs, or "". On Windows this also finds name.exe and
    name.cmd (shutil.which reads PATHEXT)."""
    found = shutil.which(name)
    dirs = os.pathsep.join(str(d) for d in extra_dirs if d)
    if not found and dirs:
        found = shutil.which(name, path=dirs)
    return found or ""


def find_claude(configured=""):
    """The Claude Code CLI: CLAUDE_BIN when it is set, else PATH, else where its installers put it."""
    if configured:
        return configured
    home = Path.home()
    if windows():
        # The native installer gives claude.exe; npm gives a claude.cmd wrapper, which mangles long prompts
        appdata = os.environ.get("APPDATA", "")
        return (find_program("claude.exe", home / ".local" / "bin")
                or find_program("claude", appdata and Path(appdata) / "npm"))
    return find_program("claude", home / ".local" / "bin", home / ".claude" / "local")


# Where install.py puts PortableGit on Windows (not %LOCALAPPDATA%, see data_folder() in install.py)
PORTABLE_GIT = Path.home() / ".local" / "share" / "homebrain" / "git"


def find_git(bash=""):
    """The git program: PATH, else on Windows the one next to Git Bash (CLAUDE_CODE_GIT_BASH_PATH, or the
    PortableGit of install.py). "" when there is none: git is optional."""
    found = shutil.which("git")
    if found or not windows():
        return found or ""
    for b in (bash, find_git_bash()):
        if b:
            top = os.path.dirname(os.path.dirname(b))
            for c in (os.path.join(top, "cmd", "git.exe"), os.path.join(top, "bin", "git.exe")):
                if os.path.isfile(c):
                    return c
    return ""


def find_git_bash(configured=""):
    """Windows: the bash.exe of Git for Windows, which Claude Code needs for its Bash tool and hooks, or "".
    Never C:\\Windows\\System32\\bash.exe, which is WSL."""
    candidates = ([configured] if configured else []) + [str(PORTABLE_GIT / "bin" / "bash.exe")]
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA", "PROGRAMW6432"):
        root = os.environ.get(base)
        if root:
            candidates.append(os.path.join(root, *(("Programs",) if base == "LOCALAPPDATA" else ()), "Git", "bin",
                                           "bash.exe"))
    git = shutil.which("git")
    if git:  # ...\Git\cmd\git.exe -> ...\Git\bin\bash.exe
        candidates.append(os.path.join(os.path.dirname(os.path.dirname(git)), "bin", "bash.exe"))
    for c in candidates:
        if c and os.path.isfile(c) and "system32" not in c.lower():
            return os.path.normpath(c)
    return ""


def default_toolbin():
    """Folder of ffmpeg and whisper-cli when TOOLBIN is not set: Homebrew on macOS, PATH elsewhere."""
    return "/opt/homebrew/bin" if macos() else ""


def tool(toolbin, name):
    """Full path of a helper program (ffmpeg, whisper-cli), looked up in TOOLBIN first, or "" when missing."""
    if toolbin:
        found = shutil.which(name, path=toolbin)
        if found:
            return found
    return shutil.which(name) or ""


def path_with(first, path):
    """PATH with `first` in front, using the separator of this system."""
    return os.pathsep.join(p for p in (first, path) if p)


# ---- Chrome, for Claude in Chrome ----

CHROME_STORE = "https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn"
CHROME_DOWNLOAD = "https://www.google.com/chrome/"
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP, Windows only
BREAKAWAY = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB: Chrome must outlive the bot's job object (automations/service.py)


def find_chrome():
    """Google Chrome where its installers put it, or "" when it is not installed."""
    if macos():
        for app in (Path("/Applications"), Path.home() / "Applications"):
            if (app / "Google Chrome.app").is_dir():
                return str(app / "Google Chrome.app")
        return ""
    if windows():
        for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            exe = Path(os.environ.get(base) or "/nonexistent") / "Google" / "Chrome" / "Application" / "chrome.exe"
            if exe.is_file():
                return str(exe)
        return find_program("chrome.exe")
    return next(filter(None, (shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium",
                                                         "chromium-browser"))), "")


def chrome_command(chrome, *args):
    """Command line that opens Chrome (with the person's usual profile) and passes it args, such as a URL."""
    if macos():
        return ["open", "-a", chrome or "Google Chrome", *args, "--args", "--profile-directory=Default"]
    return [chrome or ("chrome" if windows() else "google-chrome"), "--profile-directory=Default", *args]


def start_detached(cmd, popen=subprocess.Popen):
    """Starts a program that must keep running on its own: no console, not tied to the bot or its job."""
    opts = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if not windows():
        return popen(cmd, start_new_session=True, **opts)
    try:
        return popen(cmd, creationflags=DETACHED | BREAKAWAY, **opts)
    except OSError:  # the job this runs in does not allow leaving it: Chrome then closes with the bot
        return popen(cmd, creationflags=DETACHED, **opts)
