"""Installs what voice notes need, on Windows and Linux, the way `brew install whisper-cpp ffmpeg` does on a Mac.
Standard library only. install.py calls it; every function takes the programs it runs as arguments, so the tests
drive it with fakes and never download or install anything.

    Windows  ffmpeg with winget (Gyan.FFmpeg); whisper.cpp from the official release zip, unpacked in a folder of
             yours (%USERPROFILE%\\.local\\share\\homebrain\\whisper)
    Linux    ffmpeg with the package manager when sudo works without a password (or as root), else the command to
             run; whisper.cpp from the release when a Linux build exists and runs here, else built with cmake, else
             instructions

The whisper.cpp "latest" release has no files: the binaries come with the build releases (b5907 and so on), so
the newest release that has the wanted file is used.

Piper (the natural voice for the answers) goes into a virtual environment of yours with pip (piper-tts, the
maintained OHF-Voice/piper1-gpl, which ships wheels only). Where pip cannot do it, Windows and Linux fall back to
the standalone build of the archived rhasspy/piper (2023.11.14-2, the last one; its macOS build is broken).
"""
import glob
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

RELEASES = "https://api.github.com/repos/ggml-org/whisper.cpp/releases?per_page=15"
SOURCE = "https://github.com/ggml-org/whisper.cpp/archive/refs/tags/{tag}.tar.gz"


def fetch(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": "homebrain-installer"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def asset_name(system, machine):
    """The whisper.cpp release file for this computer, or "" when there is none."""
    arm = machine.lower() in ("arm64", "aarch64")
    if system == "win32":
        return "whisper-bin-win-cpu-arm64.zip" if arm else "whisper-bin-x64.zip"
    if system.startswith("linux"):
        return "whisper-bin-ubuntu-arm64.tar.gz" if arm else "whisper-bin-ubuntu-x64.tar.gz"
    return ""


def find_release(name, get=fetch):
    """(tag, download url) of the newest release that has the file `name`, or ("", "")."""
    try:
        releases = json.loads(get(RELEASES))
    except (OSError, ValueError):
        return "", ""
    for rel in releases if isinstance(releases, list) else []:
        for a in rel.get("assets", []):
            if a.get("name") == name:
                return rel.get("tag_name", ""), a.get("browser_download_url", "")
    return "", ""


def safe_members(names, dest):
    """Archive entries must stay inside dest: no absolute paths, no .. (a hostile archive could write anywhere)."""
    root = os.path.realpath(dest)
    for n in names:
        target = os.path.realpath(os.path.join(dest, n))
        if target != root and not target.startswith(root + os.sep):
            raise ValueError(f"unsafe path in the archive: {n}")


def unpack(data, name, dest):
    os.makedirs(dest, exist_ok=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            safe_members(z.namelist(), dest)
            z.extractall(dest)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            members = [m for m in t.getmembers() if m.isfile() or m.isdir() or m.issym()]
            safe_members([m.name for m in members], dest)
            for m in members:
                if m.issym():
                    safe_members([os.path.join(os.path.dirname(m.name), m.linkname)], dest)
            try:
                t.extractall(dest, members=members, filter="data")
            except TypeError:  # a python without extraction filters: the checks above did the same job
                t.extractall(dest, members=members)


def whisper_dir(dest, exe):
    """The folder under dest that holds whisper-cli, or ""."""
    found = glob.glob(os.path.join(dest, "**", exe), recursive=True)
    return os.path.dirname(sorted(found, key=len)[0]) if found else ""


def works(cmd, run=subprocess.run, env=None):
    try:
        r = run(cmd, capture_output=True, text=True, timeout=60, env=env)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 or "usage" in ((r.stdout or "") + (r.stderr or "")).lower()


def install_whisper(dest, system=None, machine=None, get=fetch, run=subprocess.run, note=print):
    """Downloads and unpacks the whisper.cpp release. Returns the folder with whisper-cli, or ""."""
    system, machine = system or sys.platform, machine or platform.machine()
    name = asset_name(system, machine)
    tag, url = find_release(name, get) if name else ("", "")
    if not url:
        return ""
    note(f"downloading whisper.cpp {tag} ({name})")
    try:
        unpack(get(url, timeout=600), name, dest)
    except (OSError, ValueError, zipfile.BadZipFile, tarfile.TarError) as e:
        note(t("piper_unpack", error=e))
        return ""
    exe = "whisper-cli.exe" if system == "win32" else "whisper-cli"
    folder = whisper_dir(dest, exe)
    if not folder:
        return ""
    cli = os.path.join(folder, exe)
    if system != "win32":
        os.chmod(cli, 0o755)
        if not works([cli, "--help"], run):
            # The libraries sit next to the program: a small wrapper finds them when the program alone does not
            if not works([cli, "--help"], run, env=dict(os.environ, LD_LIBRARY_PATH=folder)):
                note("the Linux build of whisper.cpp does not run on this system")
                return ""
            wrap = os.path.join(dest, "bin")
            os.makedirs(wrap, exist_ok=True)
            with open(os.path.join(wrap, "whisper-cli"), "w") as f:
                f.write(f'#!/bin/sh\nLD_LIBRARY_PATH="{folder}${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}" '
                        f'exec "{cli}" "$@"\n')
            os.chmod(os.path.join(wrap, "whisper-cli"), 0o755)
            return wrap
    return folder


def build_whisper(dest, get=fetch, run=subprocess.run, which=shutil.which, note=print):
    """Builds whisper-cli from the source of the newest release, when cmake and a C++ compiler are here."""
    if not which("cmake") or not (which("c++") or which("g++") or which("clang++")):
        return ""
    try:
        tag = next((r["tag_name"] for r in json.loads(get(RELEASES)) if r.get("tag_name", "").startswith("v")), "")
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    if not tag:
        return ""
    note(f"building whisper.cpp {tag} with cmake (a few minutes)")
    src = os.path.join(dest, "src")
    try:
        unpack(get(SOURCE.format(tag=tag), timeout=600), "src.tar.gz", src)
    except (OSError, ValueError, tarfile.TarError) as e:
        note(f"could not download the source: {e}")
        return ""
    top = next((os.path.join(src, d) for d in os.listdir(src) if os.path.isdir(os.path.join(src, d))), src)
    build = os.path.join(top, "build")
    for cmd in (["cmake", "-S", top, "-B", build, "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=OFF"],
                ["cmake", "--build", build, "-j", "--config", "Release", "--target", "whisper-cli"]):
        if run(cmd, check=False).returncode:
            return ""
    return whisper_dir(build, "whisper-cli")


def windows_ffmpeg_dir(env=None):
    """Where winget puts ffmpeg for your user (a link folder, or the unpacked package), or ""."""
    env = os.environ if env is None else env
    local = env.get("LOCALAPPDATA", "")
    if not local:
        return ""
    links = os.path.join(local, "Microsoft", "WinGet", "Links")
    if os.path.isfile(os.path.join(links, "ffmpeg.exe")):
        return links
    found = glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", "ffmpeg.exe"))
    return os.path.dirname(sorted(found)[-1]) if found else ""


def install_ffmpeg_windows(run=subprocess.run, env=None):
    run(["winget", "install", "--id", "Gyan.FFmpeg", "-e", "--source", "winget", "--silent",
         "--accept-package-agreements", "--accept-source-agreements"], check=False)
    return windows_ffmpeg_dir(env)


LINUX_PACKAGES = (("apt-get", ["apt-get", "install", "-y", "ffmpeg"]), ("dnf", ["dnf", "install", "-y", "ffmpeg-free"]),
                  ("pacman", ["pacman", "-S", "--noconfirm", "ffmpeg"]), ("zypper", ["zypper", "-n", "install", "ffmpeg"]))


def linux_ffmpeg_command(which=shutil.which):
    """The package command for ffmpeg on this Linux, or None."""
    return next((cmd for tool, cmd in LINUX_PACKAGES if which(tool)), None)


def install_ffmpeg_linux(run=subprocess.run, which=shutil.which, is_root=None):
    """Installs ffmpeg when it can be done without a password. Returns (done, command to run by hand or "")."""
    cmd = linux_ffmpeg_command(which)
    if not cmd:
        return False, ""
    root = (os.geteuid() == 0) if is_root is None else is_root
    if not root:
        sudo_ok = which("sudo") and run(["sudo", "-n", "true"], capture_output=True).returncode == 0
        if not sudo_ok:
            return False, "sudo " + " ".join(cmd)
        cmd = ["sudo", "-n"] + cmd
    return run(cmd, check=False).returncode == 0, ""


# ---- Piper ----
PIPER_PACKAGE = "piper-tts>=1.3,<2"
PIPER_RELEASE = "https://api.github.com/repos/rhasspy/piper/releases/tags/2023.11.14-2"


def piper_asset(system, machine):
    """The rhasspy/piper standalone file for this computer, or "" (checked against the GitHub API)."""
    arm = machine.lower() in ("arm64", "aarch64")
    if system == "win32":
        return "" if arm else "piper_windows_amd64.zip"
    if system.startswith("linux"):
        return "piper_linux_aarch64.tar.gz" if arm else "piper_linux_x86_64.tar.gz"
    return ""


def find_piper(candidates, run=subprocess.run):
    """The first program in candidates that answers --help, or "" (a piper already installed, e.g. with pipx)."""
    return next((c for c in candidates if c and os.path.isfile(c) and works([c, "--help"], run)), "")


PIPER_TEXT = {"piper_pip": "installing Piper with pip (about 60 MB)", "piper_program": "downloading the Piper program ({name})",
              "piper_unpack": "could not unpack it: {error}"}


def install_piper(dest, system=None, machine=None, python=None, get=fetch, run=subprocess.run, note=print,
                  t=lambda key, **kw: PIPER_TEXT[key].format(**kw)):
    """Installs Piper under dest. Returns the path of the piper program, or "" when it could not be done."""
    system, machine, python = system or sys.platform, machine or platform.machine(), python or sys.executable
    venv = os.path.join(dest, "venv")
    exe = os.path.join(venv, "Scripts", "piper.exe") if system == "win32" else os.path.join(venv, "bin", "piper")
    pip = os.path.join(venv, "Scripts" if system == "win32" else "bin", "python")
    note(t("piper_pip"))
    try:
        ok = run([python, "-m", "venv", venv], capture_output=True, timeout=600).returncode == 0 and run(
            [pip, "-m", "pip", "install", "--disable-pip-version-check", "-q", PIPER_PACKAGE],
            capture_output=True, timeout=1800).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    if ok and works([exe, "--help"], run):
        return exe
    shutil.rmtree(venv, ignore_errors=True)  # a half-made venv is only dead weight next to the program below
    name = piper_asset(system, machine)
    if not name:
        return ""
    try:
        url = next((a.get("browser_download_url", "") for a in json.loads(get(PIPER_RELEASE)).get("assets", [])
                    if a.get("name") == name), "")
    except (OSError, ValueError, AttributeError):
        url = ""
    if not url:
        return ""
    note(t("piper_program", name=name))
    try:
        unpack(get(url, timeout=600), name, os.path.join(dest, "bin"))
    except (OSError, ValueError, zipfile.BadZipFile, tarfile.TarError) as e:
        note(f"could not unpack it: {e}")
        return ""
    found = [f for f in glob.glob(os.path.join(dest, "bin", "**", "piper.exe" if system == "win32" else "piper"),
                                  recursive=True) if os.path.isfile(f)]
    exe = sorted(found, key=len)[0] if found else ""
    if exe and system != "win32":
        os.chmod(exe, 0o755)
    return exe if exe and works([exe, "--help"], run) else ""
