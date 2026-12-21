#!/usr/bin/python3 -I
"""Runs one Python script written by a family profile, closed in a macOS sandbox.

    python3 bot/sandbox.py /full/path/of/script.py [arguments]

A profile may not run code: a script can open files the guard never sees. This helper makes it possible (a 3D model, a
calculation, a chart) because the system itself, not the guard, limits what the script reaches:
- reads: python, the system libraries and the profile's own folder, without its hidden folders (chat, settings);
- writes: only the folder the script is in, which must be a subfolder of the profile's own folder, and never a hidden
  file, a link or an instructions file (CLAUDE.md, soul.md...);
- no network, no other programs, no other processes, none of the bot's environment (tokens);
- 5 minutes, 200 MB a file.
Only a profile with PROFILE_SCRIPTS=1 may call it (hooks/guard.py). macOS only: elsewhere it refuses to run anything.
Standard library only, and so are the scripts, unless the python that runs the bot has more installed.
"""
import os
import subprocess
import sys

SANDBOX = "/usr/bin/sandbox-exec"
SECONDS = 300
FILE_BYTES = 200 * 1024 * 1024
OUTPUT_CHARS = 8000
# Everything is denied, then only this is allowed. The last rule that matches wins, so the denials come at the end.
RULES = r"""(version 1)
(deny default)
(import "system.sb")
(allow process-exec (subpath (param "PYTHON")))
(allow file-read* (subpath (param "PYTHON")) (subpath "/usr/lib") (subpath "/System/Library")
    (subpath "/opt/local/lib") (subpath "/opt/homebrew/lib") (subpath "/opt/homebrew/opt")
    (subpath "/opt/homebrew/Cellar") (subpath "/usr/local/lib") (subpath "/usr/local/opt")
    (subpath "/usr/local/Cellar"))
(allow file-read-metadata %s)
(allow file-read* (subpath (param "HOME_DIR")))
(allow file-write* (subpath (param "WORK_DIR")))
(deny file-read* file-write* (regex (string-append "^" (regex-quote (param "HOME_DIR")) "/(.*/)?\\.")))
(deny file-write* (regex #"/([Cc][Ll][Aa][Uu][Dd][Ee]|[Gg][Ee][Mm][Ii][Nn][Ii]|[Aa][Gg][Ee][Nn][Tt][Ss])(\.[^/]*)?\.[Mm][Dd]$")
    (regex #"/[Ss][Oo][Uu][Ll][^/]*\.[Mm][Dd]$"))
(deny file-write-create (vnode-type SYMLINK))
(deny network*)
"""


def inside(path, folder):
    return path.startswith(folder.rstrip(os.sep) + os.sep)


def check(script, home):
    """(real path of the script, "") when a profile may run it, else ("", why not)."""
    if not home or not os.path.isdir(home):
        return "", "this is for a family profile: AGENT_PROFILE_DIR is not set"
    home, real = os.path.realpath(home), os.path.realpath(script)
    if not real.endswith(".py") or not os.path.isfile(real):
        return "", f"not a Python script: {script}"
    folder = os.path.dirname(real)
    if not inside(folder, home):
        return "", "the script must be in a subfolder of your own folder (it may write only next to itself)"
    if any(part.startswith(".") for part in os.path.relpath(real, home).split(os.sep)):
        return "", "the script cannot be in a hidden folder"
    return real, ""


def parents(*paths):
    """Every folder above these paths: python looks at them (not inside them) to resolve a path."""
    found = {"/"}
    for p in paths:
        while p != "/":
            found.add(p)
            p = os.path.dirname(p)
    return sorted(found)


def command_for(real, args, home, prefix=None):
    home, prefix = os.path.realpath(home), os.path.realpath(prefix or sys.base_prefix)
    quoted = lambda p: '"' + p.replace("\\", "\\\\").replace('"', '\\"') + '"'
    rules = RULES % " ".join(f"(literal {quoted(p)})" for p in parents(home, prefix))
    python = os.path.join(prefix, "bin", "python3")
    return [SANDBOX, "-D", f"PYTHON={prefix}", "-D", f"HOME_DIR={home}", "-D", f"WORK_DIR={os.path.dirname(real)}",
            "-p", rules, python, "-I", "-B", real, *args]


def limits():
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_BYTES, FILE_BYTES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def run(script, args, home):
    """(exit code, what to print)"""
    if sys.platform != "darwin" or not os.path.exists(SANDBOX):
        return 1, "scripts of a profile run only on macOS, where the system can close them in a sandbox"
    real, why = check(script, home)
    if why:
        return 1, why
    try:
        p = subprocess.run(command_for(real, args, home), cwd=os.path.dirname(real), stdin=subprocess.DEVNULL,
                           env={"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"}, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=SECONDS, preexec_fn=limits)
    except subprocess.TimeoutExpired:
        return 1, f"stopped after {SECONDS // 60} minutes"
    out = p.stdout.decode(errors="replace")
    return p.returncode, out if len(out) <= OUTPUT_CHARS else "...\n" + out[-OUTPUT_CHARS:]


def main():
    if len(sys.argv) < 2:
        print("usage: sandbox.py <script.py> [arguments]")
        return 2
    code, text = run(sys.argv[1], sys.argv[2:], os.environ.get("AGENT_PROFILE_DIR", ""))
    print(text.rstrip() or ("done" if not code else f"exit code {code}"))
    return code


if __name__ == "__main__":
    sys.exit(main())
