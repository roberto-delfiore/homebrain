#!/usr/bin/python3 -I
"""Prints one PDF or image on the computer's default printer.

    python3 bot/printer.py /path/to/ticket.pdf

The owner's assistant uses it for any PDF or image (a train ticket, a label from a mail attachment). A family profile
cannot run osascript or lp (the guard refuses interpreters and printers), so for a profile this helper does the one
safe thing: the file must be a PDF or an image (EXTENSIONS) inside AGENT_PROFILE_DIR, and only a profile with
PROFILE_PRINT=1 may call it (hooks/guard.py).

How it prints (command_for):
- macOS: through Preview, "print without print dialog", which is the way that works on a USB laser printer;
- Linux and other Unix: through `lp` (CUPS);
- Windows: through os.startfile(path, "print"), the program Windows has for that kind of file.
Then it shows the queue (`lpstat -o`, not on Windows), so the caller can say whether the paper is on its way.
Standard library only.
"""
import os
import shutil
import subprocess
import sys

EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".heic", ".gif", ".tif", ".tiff", ".bmp")  # what Preview opens; no size limit
PREVIEW = 'on run argv\ntell application "Preview" to print {POSIX file (item 1 of argv)} without print dialog\nend run'


def allowed_file(path, home=""):
    """The real path when `path` is a PDF or an image (under `home`, when given), else None."""
    real = os.path.realpath(os.path.expanduser(path))
    ok = real.lower().endswith(EXTENSIONS) and os.path.isfile(real)
    if ok and home:
        root = os.path.realpath(home)
        ok = os.path.commonpath([real, root]) == root
    return real if ok else None


def command_for(real, platform=sys.platform):
    """The command that prints `real` on this platform, or None on Windows (os.startfile does it there)."""
    if platform == "darwin":
        return ["osascript", "-e", PREVIEW, real]
    if platform.startswith("win"):
        return None
    return ["lp", real]


def send(real, platform=sys.platform):
    """Sends the file to the printer. Returns an error text, or "" when the job was accepted."""
    cmd = command_for(real, platform)
    if cmd is None:
        try:
            os.startfile(real, "print")  # Windows only: the program registered to print this kind of file
        except (OSError, AttributeError) as e:
            return f"no program on this computer prints this kind of file ({e})"
        return ""
    if not shutil.which(cmd[0]):
        return f"{cmd[0]} is not installed (printing works on macOS, on Linux with CUPS and on Windows)"
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return (done.stderr or done.stdout or "error").strip()[:300] if done.returncode else ""


def queue(platform=sys.platform):
    """The printer queue in one line, where `lpstat` exists."""
    if platform.startswith("win") or not shutil.which("lpstat"):
        return "not shown on this computer"
    out = subprocess.run(["lpstat", "-o"], capture_output=True, text=True, timeout=30).stdout.strip()
    return out or "empty (already out or being printed)"


def main(argv, env=os.environ, platform=sys.platform):
    home = env.get("AGENT_PROFILE_DIR") or ""
    if env.get("AGENT_VAULT_DIR") and not home:
        print("refused: a profile prints only from its own folder")  # a profile always has both, the owner neither
        return 2
    if len(argv) != 2:
        print("usage: printer.py <pdf or image>")
        return 2
    real = allowed_file(argv[1], home)
    if not real:
        print("refused: only a PDF or an image" + (" inside your own folder" if home else "") + " can be printed")
        return 2
    error = send(real, platform)
    if error:
        print("print failed:", error)
        return 1
    print("sent to the printer; queue:", queue(platform))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
