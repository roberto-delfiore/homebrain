"""Tests for automations/voice_setup.py and the voice step of install.py: installing ffmpeg and whisper.cpp on
Windows and Linux. Nothing is downloaded or installed: the network, winget, sudo and the package managers are fakes.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import importlib.util
import io
import json
import ntpath
import os
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load(rel, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vs = load("automations/voice_setup.py", "t_voice_setup")

# What the GitHub API answers: the newest release ("latest") has no files, the build release before it has them
RELEASES = json.dumps([
    {"tag_name": "v1.9.6", "assets": []},
    {"tag_name": "b5907", "assets": [
        {"name": "whisper-bin-x64.zip", "browser_download_url": "https://dl/whisper-bin-x64.zip"},
        {"name": "whisper-bin-ubuntu-x64.tar.gz", "browser_download_url": "https://dl/ubuntu-x64.tar.gz"}]},
]).encode()


def zip_bytes(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def tar_bytes(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class TestRelease(unittest.TestCase):
    def test_asset_names_were_checked_against_the_github_api(self):
        self.assertEqual(vs.asset_name("win32", "AMD64"), "whisper-bin-x64.zip")
        self.assertEqual(vs.asset_name("win32", "ARM64"), "whisper-bin-win-cpu-arm64.zip")
        self.assertEqual(vs.asset_name("linux", "x86_64"), "whisper-bin-ubuntu-x64.tar.gz")
        self.assertEqual(vs.asset_name("linux", "aarch64"), "whisper-bin-ubuntu-arm64.tar.gz")
        self.assertEqual(vs.asset_name("darwin", "arm64"), "")

    def test_the_newest_release_with_the_file_is_used(self):
        self.assertEqual(vs.find_release("whisper-bin-x64.zip", lambda url, **k: RELEASES),
                         ("b5907", "https://dl/whisper-bin-x64.zip"))
        self.assertEqual(vs.find_release("nope.zip", lambda url, **k: RELEASES), ("", ""))

        def offline(url, **k):
            raise OSError("no network")
        self.assertEqual(vs.find_release("whisper-bin-x64.zip", offline), ("", ""))

    def test_an_archive_cannot_write_outside_its_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                vs.unpack(zip_bytes({"../evil.exe": b"x"}), "a.zip", os.path.join(tmp, "d"))
            self.assertFalse(os.path.exists(os.path.join(tmp, "evil.exe")))


class TestWhisper(unittest.TestCase):
    def test_windows_zip_is_unpacked_in_a_folder_of_yours(self):
        files = {"Release/whisper-cli.exe": b"MZ", "Release/ggml.dll": b"x"}

        def get(url, **k):
            return RELEASES if "api.github.com" in url else zip_bytes(files)
        with tempfile.TemporaryDirectory() as tmp:
            folder = vs.install_whisper(tmp, "win32", "AMD64", get=get, note=lambda *a: None)
            self.assertEqual(folder, os.path.join(tmp, "Release"))
            self.assertTrue(os.path.isfile(os.path.join(folder, "whisper-cli.exe")))

    def test_linux_build_gets_a_wrapper_when_it_needs_its_libraries(self):
        def get(url, **k):
            return RELEASES if "api.github.com" in url else tar_bytes({"whisper-bin-ubuntu-x64/whisper-cli": b"ELF"})

        def run(cmd, env=None, **k):
            ok = env is not None and "LD_LIBRARY_PATH" in env  # runs only with its libraries on the path
            return subprocess.CompletedProcess(cmd, 0 if ok else 127, "", "" if ok else "libwhisper.so.1: not found")
        with tempfile.TemporaryDirectory() as tmp:
            folder = vs.install_whisper(tmp, "linux", "x86_64", get=get, run=run, note=lambda *a: None)
            self.assertEqual(folder, os.path.join(tmp, "bin"))
            wrapper = open(os.path.join(folder, "whisper-cli")).read()
            self.assertIn("LD_LIBRARY_PATH", wrapper)
            self.assertIn(os.path.join(tmp, "whisper-bin-ubuntu-x64", "whisper-cli"), wrapper)
        with tempfile.TemporaryDirectory() as tmp:
            never = lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, "", "GLIBC_2.38 not found")
            self.assertEqual(vs.install_whisper(tmp, "linux", "x86_64", get=get, run=never, note=lambda *a: None), "")

    def test_build_needs_cmake_and_a_compiler(self):
        self.assertEqual(vs.build_whisper("/x", which=lambda n: None), "")
        ran = []
        src = tar_bytes({"whisper.cpp-1.9.6/CMakeLists.txt": b""})

        def get(url, **k):
            return RELEASES if "api.github.com" in url else src

        def run(cmd, **k):
            ran.append(cmd)
            if "--build" in cmd:
                out = os.path.join(cmd[cmd.index("--build") + 1], "bin")
                os.makedirs(out)
                open(os.path.join(out, "whisper-cli"), "w").close()
            return subprocess.CompletedProcess(cmd, 0)
        with tempfile.TemporaryDirectory() as tmp:
            folder = vs.build_whisper(tmp, get=get, run=run, which=lambda n: "/usr/bin/" + n, note=lambda *a: None)
            self.assertTrue(folder.endswith(os.path.join("build", "bin")))
            self.assertEqual(ran[0][0], "cmake")


class TestFfmpeg(unittest.TestCase):
    def test_windows_finds_what_winget_installed_for_the_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin_ = os.path.join(tmp, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg_x", "ffmpeg-8.0-full", "bin")
            os.makedirs(bin_)
            open(os.path.join(bin_, "ffmpeg.exe"), "w").close()
            ran = []
            folder = vs.install_ffmpeg_windows(run=lambda cmd, **k: ran.append(cmd), env={"LOCALAPPDATA": tmp})
            self.assertEqual(folder, bin_)
            self.assertEqual(ran[0][:4], ["winget", "install", "--id", "Gyan.FFmpeg"])
            links = os.path.join(tmp, "Microsoft", "WinGet", "Links")
            os.makedirs(links)
            open(os.path.join(links, "ffmpeg.exe"), "w").close()
            self.assertEqual(vs.windows_ffmpeg_dir({"LOCALAPPDATA": tmp}), links)

    def test_linux_uses_sudo_only_without_a_password(self):
        apt = lambda n: "/usr/bin/" + n if n in ("apt-get", "sudo") else None
        ran = []
        ok = lambda cmd, **k: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0)
        self.assertEqual(vs.install_ffmpeg_linux(run=ok, which=apt, is_root=False), (True, ""))
        self.assertEqual(ran[-1], ["sudo", "-n", "apt-get", "install", "-y", "ffmpeg"])
        asks = lambda cmd, **k: subprocess.CompletedProcess(cmd, 1)
        self.assertEqual(vs.install_ffmpeg_linux(run=asks, which=apt, is_root=False),
                         (False, "sudo apt-get install -y ffmpeg"))
        ran.clear()
        vs.install_ffmpeg_linux(run=ok, which=apt, is_root=True)
        self.assertEqual(ran, [["apt-get", "install", "-y", "ffmpeg"]])
        self.assertEqual(vs.install_ffmpeg_linux(run=ok, which=lambda n: None, is_root=True), (False, ""))


class TestInstallerVoice(unittest.TestCase):
    inst = load("install.py", "t_install_voice")

    def test_model_path_has_one_kind_of_separator_on_windows(self):
        with mock.patch.object(os, "path", ntpath), \
                mock.patch.dict(os.environ, {"USERPROFILE": "C:\\Users\\ada lovelace", "WHISPER_MODEL": ""}), \
                mock.patch.object(self.inst, "ENV_FILE", "Z:\\none\\.env"):
            path = self.inst.whisper_model_path()
        self.assertEqual(path, "C:\\Users\\ada lovelace\\.cache\\whisper\\ggml-small-q5_1.bin")

    def test_unattended_windows_install_puts_both_folders_in_toolbin(self):
        inst = self.inst
        with tempfile.TemporaryDirectory() as tmp:
            wdir, fdir = os.path.join(tmp, "w"), os.path.join(tmp, "f")
            for d, exe in ((wdir, "whisper-cli"), (fdir, "ffmpeg")):
                os.makedirs(d)
                open(os.path.join(d, exe), "w").close()
                os.chmod(os.path.join(d, exe), 0o755)
            model = os.path.join(tmp, "m.bin")
            open(model, "w").close()
            env = {"TOOLBIN": "", "WHISPER_MODEL": model, "WHISPER_LANG": "", "HOMEBRAIN_VOICE": "",
                   "PATH": "/nowhere"}
            with mock.patch.dict(os.environ, env), mock.patch("sys.stdout"), \
                    mock.patch.object(inst, "ENV_FILE", os.path.join(tmp, ".env")), \
                    mock.patch.object(inst.portable, "windows", return_value=True), \
                    mock.patch.object(inst.portable, "macos", return_value=False), \
                    mock.patch.object(inst.voice, "install_ffmpeg_windows", return_value=fdir), \
                    mock.patch.object(inst.voice, "install_whisper", return_value=wdir) as whisper:
                toolbin, got_model, lang = inst.setup_voice(inst.Ui(assume_yes=True, lang="it"))
            self.assertEqual(toolbin.split(os.pathsep), [fdir, wdir])
            self.assertEqual((got_model, lang), (model, "it"))
            self.assertIn("homebrain", whisper.call_args[0][0])

    def test_windows_downloads_go_under_the_profile_not_localappdata(self):
        inst = self.inst
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(os.sep, "u", "AppData", "Local")}), \
                mock.patch.object(inst.portable, "windows", return_value=True):
            folder = str(inst.voice_folder())
            self.assertTrue(folder.endswith(os.path.join(".local", "share", "homebrain", "whisper")), folder)
            self.assertNotIn("AppData", folder)
            self.assertTrue(inst.old_voice_folder(os.path.join(os.sep, "u", "AppData", "Local", "homebrain", "whisper")))
            self.assertFalse(inst.old_voice_folder(folder))

    def test_tool_paths_are_checked_after_the_services_start(self):
        inst = self.inst
        ui = inst.Ui(assume_yes=True, lang="en")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"PATH": "/nowhere"}), \
                mock.patch("sys.stdout") as out:
            model = os.path.join(tmp, "m.bin")
            self.assertTrue(inst.check_tool_paths(ui, "", model))  # no voice set up: nothing to say
            packaged = os.path.join(tmp, "AppData", "Local", "Packages", "App_x", "LocalCache", "w")
            os.makedirs(packaged)
            exe = os.path.join(packaged, "whisper-cli")
            open(exe, "w").close()
            os.chmod(exe, 0o755)
            open(model, "w").close()
            self.assertFalse(inst.check_tool_paths(ui, packaged, model))
            said = "".join(str(c) for c in out.write.call_args_list)
            self.assertIn("ffmpeg is missing", said)
            self.assertIn("packaged app's private folder", said)

    def test_voice_can_be_skipped_unattended(self):
        inst = self.inst
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stdout"), \
                mock.patch.dict(os.environ, {"TOOLBIN": "", "HOMEBRAIN_VOICE": "0", "PATH": "/nowhere"}), \
                mock.patch.object(inst, "ENV_FILE", os.path.join(tmp, ".env")), \
                mock.patch.object(inst, "install_voice_tools") as tools:
            inst.setup_voice(inst.Ui(assume_yes=True))
        tools.assert_not_called()


class TestPiper(unittest.TestCase):
    inst = load("install.py", "t_install_piper")

    def test_asset_names_were_checked_against_the_github_api(self):
        self.assertEqual(vs.piper_asset("win32", "AMD64"), "piper_windows_amd64.zip")
        self.assertEqual(vs.piper_asset("linux", "x86_64"), "piper_linux_x86_64.tar.gz")
        self.assertEqual(vs.piper_asset("linux", "aarch64"), "piper_linux_aarch64.tar.gz")
        self.assertEqual(vs.piper_asset("darwin", "arm64"), "")  # the old macOS build does not run

    def test_pip_into_a_venv_of_yours(self):
        ran = []

        def run(cmd, **k):
            ran.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="usage: piper", stderr="")
        with tempfile.TemporaryDirectory() as tmp:
            exe = vs.install_piper(tmp, system="linux", machine="x86_64", python="py", run=run, note=lambda m: None)
        self.assertEqual(exe, os.path.join(tmp, "venv", "bin", "piper"))
        self.assertEqual(ran[0], ["py", "-m", "venv", os.path.join(tmp, "venv")])
        self.assertIn(vs.PIPER_PACKAGE, ran[1])

    def test_windows_falls_back_to_the_release_zip_when_pip_fails(self):
        release = json.dumps({"assets": [{"name": "piper_windows_amd64.zip",
                                          "browser_download_url": "https://dl/piper.zip"}]}).encode()
        get = lambda url, timeout=0: release if url == vs.PIPER_RELEASE else zip_bytes({"piper/piper.exe": b"x"})
        run = lambda cmd, **k: subprocess.CompletedProcess(cmd, 0 if cmd[0].endswith("piper.exe") and "venv" not in
                                                            cmd[0] else 1, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as tmp:
            exe = vs.install_piper(tmp, system="win32", machine="AMD64", python="py", get=get, run=run,
                                   note=lambda m: None)
            self.assertEqual(exe, os.path.join(tmp, "bin", "piper", "piper.exe"))
            self.assertEqual(vs.install_piper(tmp, system="darwin", machine="arm64", python="py", get=get, run=run,
                                              note=lambda m: None), "")

    def run_step(self, tmp, env, exe="", problem=""):
        inst = self.inst
        env = {"TTS_VOICE": "", "PIPER_BIN": "", "PIPER_MODELS": "", "PATH": "/nowhere", **env}
        with mock.patch.dict(os.environ, env), mock.patch("sys.stdout") as out, \
                mock.patch.object(inst, "ENV_FILE", os.path.join(tmp, ".env")), \
                mock.patch.object(inst, "data_folder", lambda name: inst.Path(tmp) / name), \
                mock.patch.object(inst.voice, "find_piper", return_value=""), \
                mock.patch.object(inst.voice, "install_piper", return_value=exe) as installed, \
                mock.patch.object(inst.tts_lib, "fetch_model", return_value=problem) as fetched:
            got = inst.setup_piper(inst.Ui(assume_yes=True, lang="it"))
        return got, installed, fetched, "".join(str(c) for c in out.write.call_args_list)

    def test_installer_sets_the_italian_voice(self):
        with tempfile.TemporaryDirectory() as tmp:
            got, _, fetched, _ = self.run_step(tmp, {"HOMEBRAIN_VOICE": ""}, exe="/x/piper")
            models = os.path.join(tmp, "piper", "models")
        self.assertEqual(got, {"TTS_VOICE": "piper:it_IT-serena-medium/1.15", "PIPER_BIN": "/x/piper",
                               "PIPER_MODELS": models})
        fetched.assert_called_once_with("it_IT-serena-medium", models)

    def test_a_system_voice_picked_in_the_chat_gives_way_to_the_new_piper_voice(self):
        # Windows, 2026-12-06: voice.json still said "Microsoft Elsa Desktop" and hid Serena after the install
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "vault", ".agent", "telegram")
            os.makedirs(state)
            with open(os.path.join(tmp, ".env"), "w") as f:
                f.write(f"VAULT_DIR={os.path.join(tmp, 'vault')}\n")
            chosen = os.path.join(state, "voice.json")
            with open(chosen, "w") as f:
                json.dump({"voice": "Microsoft Elsa Desktop"}, f)
            self.run_step(tmp, {"HOMEBRAIN_VOICE": ""}, exe="/x/piper")
            self.assertFalse(os.path.exists(chosen))
            with open(chosen, "w") as f:
                json.dump({"voice": "piper:it_IT-paola-medium"}, f)
            self.run_step(tmp, {"HOMEBRAIN_VOICE": ""}, exe="/x/piper")
            self.assertTrue(os.path.exists(chosen))  # a natural voice chosen in the chat stays

    def test_failure_keeps_the_system_voice_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            got, _, _, said = self.run_step(tmp, {"HOMEBRAIN_VOICE": ""}, exe="")
            self.assertEqual(got["TTS_VOICE"], "")
            self.assertIn("voce del computer", said)
            got, _, _, said = self.run_step(tmp, {"HOMEBRAIN_VOICE": ""}, exe="/x/piper", problem="no network")
            self.assertEqual(got["TTS_VOICE"], "")
            self.assertIn("no network", said)

    def test_skipped_with_homebrain_voice_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            got, installed, _, _ = self.run_step(tmp, {"HOMEBRAIN_VOICE": "0", "TTS_VOICE": "Alice"})
        installed.assert_not_called()
        self.assertEqual(got["TTS_VOICE"], "Alice")


if __name__ == "__main__":
    unittest.main()
