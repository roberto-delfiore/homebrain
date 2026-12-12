"""Installs Git for Windows for your user, silently and without admin rights. Standard library only.

Claude Code runs its Bash tool with the bash.exe of Git for Windows when it finds one, and the vault autosave
uses git. Neither is required: without Git, Claude Code uses its PowerShell tool (the guard covers it too) and
the autosave is skipped. install.py calls install(); HOMEBRAIN_GIT=0 skips it.

First choice: PortableGit from the official git-for-windows releases on GitHub (PortableGit-<ver>-64-bit.7z.exe,
or -arm64), its SHA-256 checked against the one GitHub publishes, unpacked with `-o<dir> -y` into a folder of
yours. Fallback: winget, for your user only. Every function takes what it runs as an argument, so the tests drive
it with fakes and never download anything.
"""
import hashlib
import json
import os
import platform
import re
import subprocess
import tempfile
import urllib.request

LATEST = "https://api.github.com/repos/git-for-windows/git/releases/latest"


def fetch(url, timeout=300):
    req = urllib.request.Request(url, headers={"User-Agent": "homebrain-installer"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def portable_asset(release, machine):
    """(name, download url, sha256) of the PortableGit file of this computer in a GitHub release, or None.
    The hash comes from the asset's digest, else from the table of hashes in the release notes."""
    suffix = "-arm64.7z.exe" if machine.lower() in ("arm64", "aarch64") else "-64-bit.7z.exe"
    for a in release.get("assets", []) if isinstance(release, dict) else []:
        name = a.get("name", "")
        if not (name.startswith("PortableGit-") and name.endswith(suffix)):
            continue
        digest = (a.get("digest") or "").lower()
        sha = digest[7:] if digest.startswith("sha256:") else ""
        if not sha:
            m = re.search(re.escape(name) + r"\W+([0-9a-fA-F]{64})\b", release.get("body") or "")
            sha = m.group(1).lower() if m else ""
        if sha and a.get("browser_download_url"):
            return name, a["browser_download_url"], sha
    return None


def install_portable(dest, machine=None, get=fetch, run=subprocess.run):
    """Downloads, checks and unpacks PortableGit into DEST. Returns the path of its bash.exe, or ""."""
    try:
        asset = portable_asset(json.loads(get(LATEST, 60)), machine or platform.machine())
    except (OSError, ValueError):
        return ""
    if not asset:
        return ""
    name, url, sha = asset
    try:
        data = get(url)
    except OSError:
        return ""
    if hashlib.sha256(data).hexdigest() != sha:
        return ""
    with tempfile.TemporaryDirectory() as tmp:
        exe = os.path.join(tmp, name)
        with open(exe, "wb") as f:
            f.write(data)
        os.makedirs(dest, exist_ok=True)
        try:
            run([exe, f"-o{dest}", "-y"], capture_output=True, check=False, timeout=900)
        except (OSError, subprocess.TimeoutExpired):
            return ""
    bash = os.path.join(dest, "bin", "bash.exe")
    return bash if os.path.isfile(bash) else ""


def install_winget(run=subprocess.run):
    """Fallback: Git for Windows with winget, for your user only (never the machine-wide one, which asks for admin)."""
    try:
        run(["winget", "install", "--id", "Git.Git", "-e", "--source", "winget", "--scope", "user", "--silent",
             "--accept-package-agreements", "--accept-source-agreements"], capture_output=True, check=False,
            timeout=900)
    except (OSError, subprocess.TimeoutExpired):
        pass
