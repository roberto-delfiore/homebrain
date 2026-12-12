#!/usr/bin/env python3
"""Guided setup, the same on macOS, Linux and Windows. Standard library only.

    python3 install.py                       set up the bot (on Windows also: py install.py)
    python3 install.py --no-service          everything except the background service (run the bot by hand)
    python3 install.py --yes                 accept the defaults; values can come from the environment
                                             (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, VAULT_DIR, ...)
    python3 install.py add-profile NAME      another person with their own bot, memory and permissions
                                             (--no-service and --yes work here too)
    python3 install.py remove-profile NAME   stop a profile's bot and delete its settings (its notes stay;
                                             --no-service deletes only the settings)
    python3 install.py restart               restart the bots, for example after you edit .env
    python3 install.py uninstall             stop everything; .env, logs and your vault stay

Safe to run again: it keeps your vault and your scheduled tasks, and reuses the values already in .env.
"""
import getpass
import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import webbrowser
from datetime import date, timedelta
from pathlib import Path

if sys.version_info < (3, 9):
    sys.exit("Python 3.9 or newer is needed, this is " + sys.version.split()[0])

REPO = Path(__file__).resolve().parent
ENV_FILE = REPO / ".env"
CONNECTORS_URL = "https://claude.ai/customize/connectors"  # claude.ai > Customize > Connectors
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small-q5_1.bin"
MAC_PATH = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
LINUX_PATH = "/usr/local/bin:/usr/bin:/bin"


def load(rel, name):
    # By path, so it works however python was started
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


helper = load("automations/setup_helper.py", "agent_setup_helper")
service = load("automations/service.py", "agent_service")
portable = load("bot/portable.py", "agent_portable")
text = load("automations/install_text.py", "agent_install_text")
voice = load("automations/voice_setup.py", "agent_voice_setup")
tts_lib = load("bot/voice.py", "agent_tts")
gitsetup = load("automations/git_setup.py", "agent_git_setup")
LANG = ["en"]  # the language of the messages, chosen as the first step


def T(key, **values):
    return text.t(LANG[0], key, **values)


# ---- talking to the person ----

class Ui:
    def __init__(self, assume_yes=False, lang=None):
        self.interactive = not assume_yes and sys.stdin.isatty()
        if lang:
            LANG[0] = lang

    @property
    def lang(self):
        return LANG[0]

    @staticmethod
    def t(key, **values):
        return T(key, **values)

    @staticmethod
    def step(text):
        print(f"\n== {text}", flush=True)

    @staticmethod
    def note(text):
        print(f"   {text}", flush=True)

    def ask(self, question, default=""):
        if not self.interactive:
            return default
        answer = input(f"   {question}{f' [{default}]' if default else ''}: ").strip()
        return answer or default

    def yes_no(self, question, default=False):
        # Enter keeps the default; with no keyboard (unattended) the default is the answer
        if not self.interactive:
            return default
        hint = ("[S/n]" if default else "[s/N]") if self.lang == "it" else ("[Y/n]" if default else "[y/N]")
        answer = input(f"   {question} {hint}: ").strip().lower()[:1]
        return default if not answer else answer in ("y", "s")

    def secret(self, question, missing):
        if not self.interactive:
            die(missing)
        return getpass.getpass(f"   {question}: ").strip()


def die(message):
    print(f"\n{T('error')}: {message}", file=sys.stderr)
    raise SystemExit(1)


def choose_language(ui):
    """First step: the language of this setup, of the starting vault and of voice notes. HOMEBRAIN_LANG or the
    LANGUAGE already in .env win without asking; otherwise the system language is the default, Enter keeps it."""
    forced = text.supported(os.environ.get("HOMEBRAIN_LANG")) or text.supported(env_get(ENV_FILE, "LANGUAGE"))
    if forced:
        LANG[0] = forced
        return forced
    default = text.supported(text.system_language()) or "en"
    if ui.interactive:
        ui.step(T("lang_step"))
        ui.note(T("lang_choices", default=default))
        default = text.supported(ui.ask(T("lang_ask"), default)) or default
    LANG[0] = default
    return default


# ---- settings files ----

def env_get(path, key):
    """Last value of KEY in a settings file, without quotes, or ""."""
    value = ""
    try:
        for line in Path(path).read_text().splitlines():
            if line.startswith(key + "="):
                value = line[len(key) + 1:].strip().strip("\"'")
    except OSError:
        pass
    return value


def setting(key, path=ENV_FILE, default=""):
    """A value from the environment, else from the settings file, else the default."""
    return os.environ.get(key) or env_get(path, key) or default


def make_private(path):
    """Readable by you only: mode 600 or 700, or on Windows an access list with only your user."""
    path = Path(path)
    if os.name == "posix":
        os.chmod(path, 0o700 if path.is_dir() else 0o600)
        return
    grant = f"{os.environ.get('USERNAME', '')}:{'(OI)(CI)F' if path.is_dir() else 'F'}"
    r = subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", grant], capture_output=True, text=True)
    if r.returncode:
        Ui.note(T("private_warn", path=path, why=(r.stderr or r.stdout).strip()[:200]))


def write_settings(path, header, values):
    """Writes KEY=value lines, private, keeping any other line already in the file and a .bak copy of it."""
    for value in values.values():
        if "\n" in value or "\r" in value:
            die(T("env_newline", name=path.name, value=repr(value)))
    old = path.read_text().splitlines() if path.exists() else [header]
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
        make_private(path.with_name(path.name + ".bak"))
        Ui.note(T("env_backup", name=path.name))
    lines, done = [], set()
    for line in old:
        key = line.partition("=")[0].strip()
        if key in values and "=" in line and not line.lstrip().startswith("#"):
            if key not in done:
                lines.append(f"{key}={values[key]}")
                done.add(key)
            continue
        lines.append(line)
    lines += [f"{k}={v}" for k, v in values.items() if k not in done]
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    make_private(path)  # a file copied by hand from .env.example may be readable by everyone
    Ui.note(T("env_wrote", path=path))


def check_chat_id(value):
    if not re.fullmatch(r"-?\d+", value or ""):
        die(T("tg_bad_chat", value=repr(value)))
    return value


# ---- steps shared by the owner and the profiles ----

def telegram_bot(ui, env_path, who="you", taken=()):
    token = setting("TELEGRAM_BOT_TOKEN", env_path)
    if not token:
        ui.note(T("tg_botfather"))
        token = ui.secret(T("tg_token"), T("tg_no_token"))
    for other in taken:  # two programs polling one bot steal each other's messages
        if env_get(other, "TELEGRAM_BOT_TOKEN") == token:
            die(T("tg_taken", other=other.name))
    os.environ["TELEGRAM_BOT_TOKEN"] = token
    name = helper.bot_username()
    ui.note(T("tg_bot", name=name))
    chat = setting("TELEGRAM_CHAT_ID", env_path)
    if not chat:
        # A one-time code, so a stranger who writes to the bot in these minutes cannot become its owner
        code = str(secrets.randbelow(900000) + 100000)
        link = f"https://t.me/{name}?start={code}"
        ui.note(T("tg_open_you", link=link) if who == "you" else T("tg_open_other", who=who, link=link))
        ui.note(T("tg_code", code=code))
        ui.note(T("tg_waiting"))
        chat = str(helper.find_chat(180, code))
    os.environ["TELEGRAM_CHAT_ID"] = check_chat_id(chat)
    ui.note(T("tg_chat", chat=chat))
    return token, chat, name


def service_path(claude, toolbin):
    tail = MAC_PATH if portable.macos() else LINUX_PATH if os.name == "posix" else os.environ.get("PATH", "")
    return portable.path_with(os.pathsep.join(p for p in (os.path.dirname(claude), toolbin) if p), tail)


def start_services(ui, jobs, claude, toolbin):
    """Installs the jobs as background services. False when this system has no service manager to use."""
    svc = service.backend(repo=REPO)
    if not svc.available():
        ui.note(T("svc_none"))
        return False
    svc.prepare()
    path = service_path(claude, toolbin)
    migrate_services(svc, path)
    for job in jobs:
        try:
            svc.install(job, path)
            if job.at is None and not svc.wait_running(job.name):
                die(T("svc_not_started", log=svc.logs / (job.log + '.err.log')))
        except service.ServiceError as e:
            die(str(e))
        ui.note(job_line(job))
    return True


def job_line(job):
    """The installer's line for a background job, in the chosen language (job.what is the English one)."""
    base, _, who = job.name.partition(".")
    key = f"job_{base}" + ("_profile" if who else "")
    minute = job.at[2] if job.at else 0
    return T(key, name=who, minute=minute) if key in text.TEXT else job.what


def migrate_services(svc, path, reinstall=True):
    """Services from before the rename get the new names (local.homebrain.*, homebrain-*), in one line."""
    try:
        moved = service.migrate(svc, path, reinstall)
    except service.ServiceError as e:
        die(str(e))
    if moved:
        Ui.note(T("svc_migrated" if reinstall else "svc_migrated_removed", names=", ".join(moved)))
    return moved


def env_service_path():
    """The PATH of the services, from the settings already in .env (restart and uninstall do not ask again)."""
    claude = env_get(ENV_FILE, "CLAUDE_BIN") or portable.find_claude("")
    return service_path(claude or "", env_get(ENV_FILE, "TOOLBIN") or portable.default_toolbin())


def hand_command(profile=""):
    cmd = f'{portable.python_cmd()} -I -X utf8 "{REPO / "bot" / "telegram_listener.py"}"'
    return cmd + (f" --profile {profile}" if profile else "")


# ---- the owner ----

def setup_git(ui):
    """Windows: Git for Windows for your user, by default and without admin (automations/git_setup.py). Optional:
    without it Claude Code uses its PowerShell tool and the autosave is skipped. HOMEBRAIN_GIT=0 skips it."""
    bash = portable.find_git_bash(setting("CLAUDE_CODE_GIT_BASH_PATH"))
    if not bash and os.environ.get("HOMEBRAIN_GIT") != "0":
        ui.note(T("req_git_installing"))
        bash = gitsetup.install_portable(str(data_folder("git")))
        if not bash:
            gitsetup.install_winget()
            bash = portable.find_git_bash()
    if not bash:
        os.environ.pop("CLAUDE_CODE_GIT_BASH_PATH", None)
        ui.note(T("req_no_git_bash"))
        return ""
    os.environ["CLAUDE_CODE_GIT_BASH_PATH"] = bash  # for the login check below, and written to .env
    ui.note(T("req_git_bash", path=bash))
    return bash


def check_requirements(ui):
    ui.step(T("req_step"))
    if portable.macos():
        # The LaunchAgents run the system python3, which needs the command line tools
        r = subprocess.run(["/usr/bin/python3", "-c", "import sys; sys.exit(sys.version_info < (3, 9))"],
                           capture_output=True) if os.path.exists("/usr/bin/python3") else None
        if not r or r.returncode:
            die(T("req_mac_python"))
    ui.note(f"python: {sys.version.split()[0]} ({sys.executable})")
    claude = portable.find_claude(setting("CLAUDE_BIN"))
    if not claude or not Path(claude).is_file():
        die(T("req_no_claude"))
    ui.note(f"claude: {claude}")
    if portable.windows():
        setup_git(ui)
    if os.environ.get("ANTHROPIC_API_KEY"):
        ui.note(T("req_api_key"))
    if os.environ.get("SKIP_CLAUDE_CHECK") != "1":
        ui.note(T("req_asking"))
        try:
            r = subprocess.run([claude, "-p", "Reply with the single word OK."], capture_output=True, text=True,
                               cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL, timeout=180)
            reply = (r.stdout + r.stderr).strip()[-300:]
        except (OSError, subprocess.TimeoutExpired) as e:
            reply = str(e)
        if "OK" not in reply:
            die(T("req_bad_answer", reply=reply))
        ui.note(T("req_logged_in"))
    return claude


def starting_files(lang):
    """Folders the starting vault is copied from, the first one winning: the files translated in vault-<lang>/,
    then vault/ for everything else."""
    local = REPO / f"vault-{lang}"
    return ([local] if lang != "en" and local.is_dir() else []) + [REPO / "vault"]


def copy_starting_vault(vault, lang):
    """Copies the starting vault in the chosen language. A file that already exists is never overwritten."""
    keep = lambda s, d: None if os.path.exists(d) else shutil.copy2(s, d)
    for source in starting_files(lang):
        shutil.copytree(source, vault, dirs_exist_ok=True, copy_function=keep)


# Lines found only in the English examples of earlier versions (the Alex Doe vault with the assistant Juno)
OLD_EXAMPLES = {"CLAUDE.md": "with Alex's habits in `soul.md`", "soul.md": "I am Juno, the assistant of Alex Doe"}


def example_files(vault, lang):
    """Starting files of VAULT that are still untouched English examples (the old Alex Doe ones, or for another
    language the English starter as shipped), with the file that replaces each in LANG."""
    found = []
    for name, marker in OLD_EXAMPLES.items():
        try:
            current = (vault / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        english = (REPO / "vault" / name).read_text(encoding="utf-8")
        new = next(d / name for d in starting_files(lang) if (d / name).is_file())
        if (marker in current or (lang != "en" and current == english)) \
                and current != new.read_text(encoding="utf-8"):
            found.append((vault / name, new))
    return found


def refresh_example_files(ui, vault):
    """An existing vault from an earlier English install: its untouched example files make the assistant speak
    English or play Alex's assistant. Replaces just those with the version in the chosen language, keeping a .bak."""
    found = example_files(vault, ui.lang)
    if not found:
        return
    ui.note(T("vault_examples", files=", ".join(p.name for p, _ in found)))
    if ui.interactive and not ui.yes_no(T("vault_examples_ask")):
        return
    for path, new in found:
        shutil.copy2(path, path.with_name(path.name + ".bak"))
        shutil.copy2(new, path)
    ui.note(T("vault_examples_done"))


def setup_vault(ui):
    ui.step(T("vault_step"))
    ui.note(T("vault_what"))
    default = str(Path.home() / "homebrain-memory")
    vault = os.environ.get("VAULT_DIR") or ui.ask(T("vault_where"), env_get(ENV_FILE, "VAULT_DIR") or default)
    vault = Path(os.path.expanduser(vault)).absolute()
    if "\n" in str(vault) or "\r" in str(vault):
        die(T("vault_newline"))
    if not vault.exists():
        copy_starting_vault(vault, ui.lang)
        make_private(vault)
        ui.note(T("vault_created", vault=vault))
    elif (vault / "CLAUDE.md").is_file():
        ui.note(T("vault_existing", vault=vault))
        refresh_example_files(ui, vault)
    else:
        ui.note(T("vault_no_claude_md", vault=vault))
        if ui.yes_no(T("vault_copy_ask")):
            copy_starting_vault(vault, ui.lang)
        else:
            ui.note(T("vault_copy_skip"))
    return vault


def data_folder(name):
    """Per-user folder for what this setup downloads (Windows and Linux): ~/.local/share/homebrain/<name>. On
    Windows not %LOCALAPPDATA%: from the terminal of a packaged (MSIX) app, writes there are redirected into the
    package's LocalCache, where the bot started by Task Scheduler cannot see them."""
    return Path.home() / ".local" / "share" / "homebrain" / name


def voice_folder():
    return data_folder("whisper")


def old_voice_folder(path):
    """True for the whisper folder of earlier versions on Windows (%LOCALAPPDATA%\\homebrain\\...): from a packaged
    app's terminal it may exist only for the installer, so whisper.cpp goes again into data_folder()."""
    local = os.environ.get("LOCALAPPDATA", "")
    if not (portable.windows() and local):
        return False
    old = os.path.normcase(os.path.join(local, "homebrain"))
    return os.path.normcase(os.path.normpath(path)).startswith(old)


def check_tool_paths(ui, toolbin, model):
    """After the services start: the voice tools and the model must exist where the bot will look for them. A path
    inside AppData\\Local\\Packages is a packaged app's private copy, invisible to the bot."""
    tools = {name: portable.tool(toolbin, name) for name in ("whisper-cli", "ffmpeg")}
    if not any(tools.values()) and not os.path.isfile(model):
        return True  # voice notes were not set up: nothing to check
    problems = [T("paths_missing", what=name) for name, path in tools.items() if not path]
    problems += [] if os.path.isfile(model) else [T("paths_missing", what=model)]
    for path in [p for p in tools.values() if p] + ([model] if os.path.isfile(model) else []):
        real = os.path.realpath(path)
        if "appdata\\local\\packages" in real.lower().replace("/", "\\"):
            problems.append(T("paths_packaged", what=real))
    for line in problems:
        ui.note(line)
    return not problems


def install_voice_tools(ui, whisper, ffmpeg):
    """Installs what is missing of whisper-cli and ffmpeg. Returns the folders to add to TOOLBIN."""
    folders = []
    if portable.macos():
        if shutil.which("brew"):
            subprocess.run(["brew", "install", "whisper-cpp", "ffmpeg"], check=False)
        else:
            ui.note(T("voice_no_brew"))
        return folders
    if not ffmpeg:
        if portable.windows():
            folders.append(voice.install_ffmpeg_windows())
        else:
            done, by_hand = voice.install_ffmpeg_linux()
            if by_hand:
                ui.note(T("voice_ffmpeg_by_hand", cmd=by_hand))
            elif not done:
                ui.note(T("voice_ffmpeg_manual"))
    if not whisper:
        dest = voice_folder()
        found = voice.install_whisper(str(dest), note=ui.note) or (
            "" if portable.windows() else voice.build_whisper(str(dest), note=ui.note))
        if not found:
            ui.note(T("voice_whisper_manual"))
        folders.append(found)
    return [f for f in folders if f]


def whisper_model_path():
    """WHISPER_MODEL with one kind of separator (on Windows it was C:\\Users\\x/.cache/... before)."""
    default = os.path.join("~", ".cache", "whisper", "ggml-small-q5_1.bin")
    return os.path.normpath(os.path.expanduser(setting("WHISPER_MODEL", default=default)))


def whisper_language(language):
    """The language of voice notes follows LANGUAGE: WHISPER_LANG set in the environment for this run wins, and the
    one already in .env stays only while LANGUAGE in .env is still the chosen one."""
    if os.environ.get("WHISPER_LANG"):
        return os.environ["WHISPER_LANG"]
    kept = env_get(ENV_FILE, "WHISPER_LANG")
    return kept if kept and env_get(ENV_FILE, "LANGUAGE") == language else language


def setup_voice(ui):
    ui.step(T("voice_step"))
    toolbin = os.pathsep.join(d for d in setting("TOOLBIN").split(os.pathsep) if d and not old_voice_folder(d))
    model = whisper_model_path()
    lang = whisper_language(ui.lang)
    wanted = os.environ.get("HOMEBRAIN_VOICE")  # unattended: install unless HOMEBRAIN_VOICE=0

    def offer(question):
        if wanted in ("0", "1"):
            return wanted == "1"
        return ui.yes_no(question) if ui.interactive else True
    whisper, ffmpeg = portable.tool(toolbin, "whisper-cli"), portable.tool(toolbin, "ffmpeg")
    if not (whisper and ffmpeg) and offer(T("voice_brew") if portable.macos() else T("voice_install_ask")):
        added = install_voice_tools(ui, whisper, ffmpeg)
        toolbin = os.pathsep.join(dict.fromkeys(p for p in toolbin.split(os.pathsep) + added if p))
        whisper, ffmpeg = portable.tool(toolbin, "whisper-cli"), portable.tool(toolbin, "ffmpeg")
    if whisper and ffmpeg:
        toolbin = toolbin or os.pathsep.join(dict.fromkeys((os.path.dirname(whisper), os.path.dirname(ffmpeg))))
        ui.note(T("voice_found", dir=os.path.dirname(whisper)))
        if not os.path.isfile(model) and offer(T("voice_model_ask")):
            os.makedirs(os.path.dirname(model), exist_ok=True)
            urllib.request.urlretrieve(MODEL_URL, model + ".part")
            os.replace(model + ".part", model)
    else:
        ui.note(T("voice_skipped"))
    return toolbin or portable.default_toolbin(), model, lang


def piper_folder():
    return data_folder("piper")


def drop_system_voice_choice():
    # A voice picked in the chat (STATE/voice.json) wins over TTS_VOICE. A system voice chosen before Piper existed
    # would hide the natural voice just installed: that choice is dropped, a Piper one is kept.
    vault = env_get(ENV_FILE, "VAULT_DIR")
    chosen = Path(os.path.expanduser(vault), ".agent", "telegram", "voice.json") if vault else None
    try:
        if chosen and chosen.is_file() and (tts_lib.parse(json.loads(chosen.read_text()).get("voice", ""))
                                            or ("say",))[0] != "piper":
            chosen.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def setup_piper(ui):
    """Piper, the natural offline voice for the answers, with one voice for the chosen language. Returns the
    settings to write (TTS_VOICE, PIPER_BIN, PIPER_MODELS); when Piper cannot be had, the system voice stays."""
    kept = {k: setting(k) for k in ("TTS_VOICE", "PIPER_BIN", "PIPER_MODELS")}
    wanted = os.environ.get("HOMEBRAIN_VOICE")
    if wanted == "0" or (wanted != "1" and ui.interactive and not ui.yes_no(T("voice_piper_ask"), default=True)):
        return kept
    models = kept["PIPER_MODELS"] or str(piper_folder() / "models")
    exe = voice.find_piper([kept["PIPER_BIN"], shutil.which("piper") or "",
                            str(Path.home() / ".local" / "bin" / "piper")])
    if exe:
        ui.note(T("voice_piper_found", path=exe))
    else:
        exe = voice.install_piper(str(piper_folder()), note=ui.note, t=ui.t)
    tts = kept["TTS_VOICE"] or tts_lib.default_voice(ui.lang)
    engine = (tts_lib.parse(tts) or ("say", "", 1))[0]
    problem = ""
    if exe and engine == "piper":
        ui.note(T("voice_piper_model"))
        problem = tts_lib.fetch_model(tts_lib.parse(tts)[1], models)
        if problem and not tts_lib.check(tts, piper_models=models):
            problem = ""  # a voice of your own, already in the folder
    if not exe or problem:
        problem and ui.note(problem)
        ui.note(T("voice_piper_failed"))
        return kept
    ui.note(T("voice_piper_ok", voice=tts))
    if (tts_lib.parse(kept["TTS_VOICE"]) or ("say",))[0] != "piper":
        drop_system_voice_choice()
    return {"TTS_VOICE": tts, "PIPER_BIN": exe, "PIPER_MODELS": models}


def setup_browser(ui):
    """Claude in Chrome: the extension in the person's own Chrome. Returns "1" or "0" for BROWSER."""
    ui.step(ui.t("browser_step"))
    kept = env_get(ENV_FILE, "BROWSER")
    if os.environ.get("HOMEBRAIN_BROWSER") in ("0", "1"):
        kept = os.environ["HOMEBRAIN_BROWSER"]
        if kept == "0":
            ui.note(ui.t("browser_off"))
            return "0"
    elif kept in ("0", "1"):
        ui.note(ui.t("browser_kept", value=kept))
        return kept
    ui.note(ui.t("browser_what"))
    chrome = portable.find_chrome()
    if not chrome:
        ui.note(ui.t("browser_no_chrome", url=portable.CHROME_DOWNLOAD))
        return "0"
    if kept == "1" or ui.yes_no(ui.t("browser_ask"), default=True):  # on by default: one of the first things to set up
        if ui.interactive:
            ui.note(ui.t("browser_steps"))
            try:
                portable.start_detached(portable.chrome_command(chrome, portable.CHROME_STORE))
            except OSError:
                pass
            ui.note(ui.t("browser_open_by_hand", url=portable.CHROME_STORE))
            ui.ask(ui.t("browser_wait"))
        ui.note(ui.t("browser_on"))
        return "1"
    ui.note(ui.t("browser_off"))
    return "0"


def setup_login(ui, claude):
    """A one-year token from `claude setup-token`, typed hidden. Returns (token, expiry date or None)."""
    ui.step(T("login_step"))
    token = setting("CLAUDE_CODE_OAUTH_TOKEN")
    if token:
        ui.note(T("login_kept"))
        return token, None
    ui.note(T("login_what"))
    if not ui.yes_no(T("login_ask")):
        ui.note(T("login_skip"))
        return "", None
    ui.note(T("login_run"))
    subprocess.run([claude, "setup-token"], check=False)
    token = getpass.getpass(f"   {T('login_paste')}: ").strip()
    if not re.fullmatch(r"sk-ant-[A-Za-z0-9_-]{20,}", token):
        ui.note(T("login_bad"))
        return "", None
    expiry = date.today() + timedelta(days=365)
    ui.note(T("login_on", date=expiry))
    return token, expiry


def connected_accounts(claude):
    """Names of the claude.ai Google connectors that `claude mcp list` shows (no model run, no tokens)."""
    try:
        r = subprocess.run([claude, "mcp", "list"], capture_output=True, text=True, timeout=90,
                           stdin=subprocess.DEVNULL, cwd=tempfile.gettempdir())
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = r.stdout or ""
    return [n for n in ("Gmail", "Google Calendar", "Google Drive") if n.split()[-1] in out]


def setup_connectors(ui, claude):
    """Guides the person to connect Gmail, Calendar and Drive on claude.ai. True when they are (or are said to be)."""
    ui.step(T("conn_step"))
    if os.environ.get("HOMEBRAIN_CONNECTORS") in ("0", "1"):
        if os.environ["HOMEBRAIN_CONNECTORS"] == "0":
            ui.note(T("conn_off", url=CONNECTORS_URL))
        return os.environ["HOMEBRAIN_CONNECTORS"] == "1"
    ui.note(T("conn_what"))
    found = connected_accounts(claude) if ui.interactive and os.environ.get("SKIP_CLAUDE_CHECK") != "1" else []
    if found:
        ui.note(T("conn_found", names=", ".join(found)))
        return True
    if not ui.yes_no(T("conn_ask")):
        ui.note(T("conn_skip", url=CONNECTORS_URL))
        return False
    ui.note(T("conn_steps", url=CONNECTORS_URL))
    try:
        webbrowser.open(CONNECTORS_URL)
    except webbrowser.Error:
        pass
    ui.ask(T("browser_wait"))
    found = connected_accounts(claude)
    ui.note(T("conn_found", names=", ".join(found)) if found else T("conn_none"))
    return True


def setup_mailwatch(ui, connected):
    """Mail watch (automations/mailwatch.py): offered only when Gmail is connected, off by default. Returns the value
    for MAIL_WATCH: "on", "off", or the one already in .env. HOMEBRAIN_MAILWATCH=0 or 1 answers without asking."""
    kept = env_get(ENV_FILE, "MAIL_WATCH")
    wanted = os.environ.get("HOMEBRAIN_MAILWATCH")
    if wanted in ("0", "1"):
        return "on" if wanted == "1" else "off"
    if kept in ("on", "off"):
        if connected:
            ui.step(T("mail_step"))
            ui.note(T("mail_kept", value=kept))
        return kept
    if not connected:
        return ""
    ui.step(T("mail_step"))
    ui.note(T("mail_what"))
    return "on" if ui.yes_no(T("mail_ask")) else "off"


def setup_awake(ui):
    """Keeps the computer from sleeping where this can be done without admin rights. True: install the macOS
    caffeinate LaunchAgent."""
    ui.step(T("awake_step"))
    ui.note(T("awake_what"))
    wanted = os.environ.get("HOMEBRAIN_AWAKE")
    if portable.macos():
        on = wanted == "1" or (wanted is None and ui.yes_no(T("awake_mac_ask")))
        ui.note(T("awake_mac_battery"))
        return on
    if portable.windows():
        if wanted == "1" or (wanted is None and ui.yes_no(T("awake_win_ask"))):
            try:
                ok = subprocess.run(["powercfg", "/change", "standby-timeout-ac", "0"], capture_output=True,
                                    timeout=30).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
            ui.note(T("awake_win_done") if ok else T("awake_win_manual"))
        ui.note(T("awake_win_lid"))
        return False
    ui.note(T("awake_linux"))
    return False


def setup_routines(ui, vault, connected):
    """The scheduled tasks to start with, in the chosen language, or None when scheduled.json already exists."""
    ui.step(T("routine_step"))
    path = vault / ".agent" / "telegram" / "scheduled.json"
    if path.exists():
        ui.note(T("routine_kept", path=path))
        return None
    wanted = os.environ.get("HOMEBRAIN_ROUTINES")  # unattended: both, unless HOMEBRAIN_ROUTINES=0

    def want(question):
        return wanted != "0" if not ui.interactive or wanted in ("0", "1") else ui.yes_no(question)
    tasks = []
    what = T("routine_morning_full") if connected else T("routine_morning_vault")
    if want(T("routine_morning_ask", what=what)):
        tasks.append({"time": "07:00", "repeat": "weekdays",
                      "text": T("routine_morning_text") + ("" if connected else T("routine_morning_novault"))})
    if want(T("routine_weekly_ask")):
        tasks.append({"weekday": 1, "time": "08:00", "repeat": "week", "text": T("routine_weekly_text")})
    return tasks


def add_reminder(vault, at, message):
    """Adds one task to scheduled.json, keeping what is there."""
    path = vault / ".agent" / "telegram" / "scheduled.json"
    try:
        tasks = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tasks = []
    tasks = tasks if isinstance(tasks, list) else []
    tasks.append({"at": at, "text": message})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tasks, indent=1, ensure_ascii=False), encoding="utf-8")


def install(args):
    ui = Ui(args.yes)
    language = choose_language(ui)
    claude = check_requirements(ui)
    oauth, expiry = setup_login(ui, claude)
    vault = setup_vault(ui)
    ui.step(T("tg_step"))
    token, chat, bot = telegram_bot(ui, ENV_FILE)
    assistant = setting("ASSISTANT_NAME")  # usually empty: the assistant asks for its name in the first chat
    toolbin, model, lang = setup_voice(ui)
    piper = setup_piper(ui)
    browser = setup_browser(ui)
    connected = setup_connectors(ui, claude)
    mailwatch = setup_mailwatch(ui, connected)
    awake = setup_awake(ui)
    routines = setup_routines(ui, vault, connected)

    ui.step(T("env_step"))
    write_settings(ENV_FILE, T("env_header"), {"LANGUAGE": language,
        "TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": chat, "VAULT_DIR": str(vault), "CLAUDE_BIN": claude,
        "CLAUDE_MODEL": setting("CLAUDE_MODEL"), "TOOLBIN": toolbin, "WHISPER_MODEL": model, "WHISPER_LANG": lang,
        **piper, "ASSISTANT_NAME": assistant, "BROWSER": browser,
        **({"MAIL_WATCH": mailwatch} if mailwatch else {}),
        "AUTO_UPDATE": os.environ.get("HOMEBRAIN_AUTO_UPDATE") or setting("AUTO_UPDATE"),
        **({"CLAUDE_CODE_OAUTH_TOKEN": oauth} if oauth else {}),
        **({"CLAUDE_CODE_GIT_BASH_PATH": os.environ.get("CLAUDE_CODE_GIT_BASH_PATH", "")}
           if portable.windows() else {})})

    ui.step(T("sched_step"))
    helper.schedule(str(vault), routines, say=lambda key, **values: ui.note(T("sched_" + key, **values)))
    if expiry:  # a month before the token runs out
        add_reminder(vault, f"{expiry - timedelta(days=30):%Y-%m-%d} 09:00", T("login_reminder", date=expiry))

    ui.step(T("svc_step"))
    jobs = service.owner_jobs() + ([service.awake_job()] if awake else [])
    if args.no_service or not start_services(ui, jobs, claude, toolbin):
        ui.note(T("svc_by_hand", cmd=hand_command()))
    check_tool_paths(ui, toolbin, model)
    ui.step(T("test_step"))
    os.environ["LANGUAGE"] = LANG[0]
    helper.send_test()
    ui.note(T("test_check", bot=bot))
    ui.note(T("updates_note"))
    print("\n" + T("all_set", logs=REPO / "logs"))


# ---- profiles ----

def profile_name(name):
    if not name:
        die("which profile? Example: python3 install.py add-profile ana")
    if not re.match(r"[a-z]", name):
        die("the profile name must start with a lower case letter")
    if not re.fullmatch(r"[a-z0-9_-]+", name):
        die("the profile name can only have lower case letters, digits, - and _")
    if name == "owner":
        die("owner is reserved for the main user, pick another name")
    if len(name) > 24:
        die("the profile name can have at most 24 characters")
    return name


def choice(ui, key, env_path, question, default, allowed):
    value = os.environ.get(key) or env_get(env_path, key) or ui.ask(question, default)
    if value not in allowed:
        die(f"{key} must be {' or '.join(allowed)}, got: {value!r}")
    return value


def add_profile(args):
    name = profile_name(args.name)
    ui = Ui(args.yes)
    profile_env = REPO / f".env.{name}"
    ui.step(T("prof_step_check"))
    if not ENV_FILE.exists():
        die("no .env yet: run 'python3 install.py' first, the profile shares its vault and Claude login.")
    vault = Path(os.path.expanduser(env_get(ENV_FILE, "VAULT_DIR")))
    if not vault.is_dir():
        die(f"VAULT_DIR in .env is not a folder: {vault}")
    claude = env_get(ENV_FILE, "CLAUDE_BIN")
    if not claude or not Path(claude).is_file():
        die(f"CLAUDE_BIN in .env is not a program: {claude}")
    toolbin = env_get(ENV_FILE, "TOOLBIN") or portable.default_toolbin()
    home = vault / ".agent" / "profiles" / name
    ui.note(T("prof_where", name=name, home=home))

    ui.step(T("prof_step_rights"))
    ui.note(T("prof_vault_note"))
    access = choice(ui, "PROFILE_VAULT", profile_env, T("prof_vault_ask"), "read", ("none", "read", "write"))
    ui.note(T("prof_actions_note"))
    actions = choice(ui, "PROFILE_ACTIONS", profile_env, T("prof_actions_ask"), "ask", ("ask", "deny"))
    ui.note(T("prof_mcp_note"))
    mcp = choice(ui, "PROFILE_MCP", profile_env, T("prof_mcp_ask"), "0", ("0", "1"))
    ui.note(T("prof_handoff_note"))
    handoff = choice(ui, "HANDOFF", profile_env, T("prof_handoff_ask"), "0",
                     ("0", "1"))
    display = setting("DISPLAY_NAME", profile_env) or ui.ask(T("prof_display_ask"), name.capitalize())
    lang = setting("WHISPER_LANG", profile_env) or ui.ask(T("prof_voice_ask"),
                                                          env_get(ENV_FILE, "WHISPER_LANG"))

    ui.step(T("prof_step_bot"))
    ui.note(T("prof_bot_note"))
    others = [p for p in sorted(REPO.glob(".env*")) if p != profile_env and p.name != ".env.example"
              and not p.name.endswith(".bak")]
    token, chat, bot = telegram_bot(ui, profile_env, who=name, taken=others)
    if chat == env_get(ENV_FILE, "TELEGRAM_CHAT_ID"):
        die("that is your own chat id. Each person writes to their own bot from their own Telegram account.")

    ui.step(f"Writing .env.{name}")
    write_settings(profile_env, f"# Written by install.py for the profile {name}. Never commit this file. Settings "
                                "you do not repeat here come from .env.", {
        "TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": chat, "PROFILE_VAULT": access, "PROFILE_ACTIONS": actions,
        "PROFILE_MCP": mcp, "HANDOFF": handoff, "DISPLAY_NAME": display, "WHISPER_LANG": lang,
        "TTS_VOICE": setting("TTS_VOICE", profile_env)})

    ui.step(T("prof_step_folder"))
    for sub in ("00_inbox", "01_wiki", ".agent/prompts"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    make_private(home.parent)
    make_private(home)
    for f in ("soul.md", "CLAUDE.md"):  # copied once, anything the profile already has is kept
        template = next((d / ".agent" / "profile_template" / f for d in starting_files(ui.lang)
                         if (d / ".agent" / "profile_template" / f).is_file()), None)
        if template and not (home / f).exists():
            (home / f).write_text(template.read_text(encoding="utf-8").replace("__NAME__", name), encoding="utf-8")
    scratch = home / "00_inbox" / "scratch.md"
    if not scratch.exists():
        scratch.write_text("# Inbox\n\nRaw notes to sort.\n")
    ui.note(T("prof_folder_note"))

    ui.step(T("svc_step"))
    if args.no_service or not start_services(ui, service.profile_jobs(name), claude, toolbin):
        ui.note(T("svc_by_hand", cmd=hand_command(name)))
        return
    ui.step(T("test_step"))
    os.environ["LANGUAGE"] = LANG[0]
    helper.send_test()
    ui.note(T("prof_check", name=name, bot=bot))
    print("\n" + T("prof_all_set", name=name, logs=REPO / "logs"))


def remove_profile(args):
    name = profile_name(args.name)
    svc = None if args.no_service else service.backend(repo=REPO)
    for job in service.profile_jobs(name) if svc else ():
        if svc.remove(job.name):
            print(f"stopped and removed {job.label}")
        if svc.legacy().remove(job.name):  # the same job under its name from before the rename
            print(f"stopped and removed {service.LEGACY_PREFIX}.{job.name}")
    profile_env = REPO / f".env.{name}"
    if profile_env.exists():
        profile_env.unlink()
        print(f"removed {profile_env} (the bot token is gone from this computer)")
    print(f"The notes of {name} are still in the vault, under .agent/profiles/{name}. "
          "Delete that folder by hand if you want them gone.")


# ---- running services ----

def restart(args):
    svc = service.backend(repo=REPO)
    if svc.available():
        migrate_services(svc, env_service_path())
    bots = [n for n in svc.installed() if n == "bot" or n.startswith("bot.")]
    if not bots:
        die("no bot is installed as a service. Run 'python3 install.py' first.")
    for name in bots:
        svc.restart(name)
        print(f"restarted {name}")


def uninstall(args):
    svc = service.backend(repo=REPO)
    if svc.available():
        migrate_services(svc, "", reinstall=False)
    names = svc.installed()
    for name in names:
        svc.remove(name)
        print(f"stopped and removed {service.PREFIX}.{name}")
    if not names:
        print("no background service was installed")
    print("\nLeft in place:")
    print(f"  {ENV_FILE} (bot token and chat id)")
    if [p for p in REPO.glob(".env.*") if not p.name.endswith((".example", ".bak"))]:
        print("  the .env.<name> files of the profiles (remove one with: python3 install.py remove-profile <name>)")
    if (REPO / "logs").is_dir():
        print(f"  {REPO / 'logs'}")
    vault = env_get(ENV_FILE, "VAULT_DIR")
    if vault:
        print(f"  {vault} (your notes, untouched)")
    print("To reinstall later: python3 install.py")


# ---- command line ----

class Args:
    def __init__(self, argv):
        flags = {a for a in argv if a.startswith("-")}
        words = [a for a in argv if not a.startswith("-")]
        for flag in flags - {"-y", "--yes", "--no-service", "--remove", "-h", "--help"}:
            die(f"unknown option: {flag} (try --help)")
        self.yes = bool(flags & {"-y", "--yes"})
        self.no_service = "--no-service" in flags
        self.command = words.pop(0) if words and words[0] in COMMANDS else "install"
        if "--remove" in flags:  # the old ./add-profile.sh --remove NAME
            self.command = "remove-profile"
        if flags & {"-h", "--help"}:
            self.command = "help"
        takes_name = self.command in ("add-profile", "remove-profile")
        if len(words) > takes_name:
            die("one profile at a time" if takes_name else f"unexpected words: {' '.join(words)} (try --help)")
        self.name = words[0] if words else ""


COMMANDS = {"install": install, "add-profile": add_profile, "remove-profile": remove_profile, "restart": restart,
            "uninstall": uninstall}


def main(argv):
    # Commands other than the first install speak the language chosen then
    LANG[0] = (text.supported(os.environ.get("HOMEBRAIN_LANG")) or text.supported(env_get(ENV_FILE, "LANGUAGE"))
               or text.supported(text.system_language()) or "en")
    args = Args(argv)
    if args.command == "help":
        print(__doc__.strip())
        return 0
    try:
        COMMANDS[args.command](args)
    except KeyboardInterrupt:
        print("\n" + T("stopped"))
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
