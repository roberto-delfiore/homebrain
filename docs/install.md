# Install

About five minutes, most of it spent in Telegram. The procedure is the same on macOS, Linux and Windows. It is tested on macOS; Linux and Windows are covered by automated tests with fake service managers and have not yet been tried on real machines, so reports are welcome.

You need a computer that stays on and a Claude Pro or Max plan.

Never used a terminal? The [step-by-step guide](https://roberto-delfiore.github.io/homebrain/) (English and Italian) walks through every screen, for Windows, Mac and Linux. This page has the technical details.

## Before you start

1. Create a bot in Telegram. Open a chat with @BotFather, send `/newbot`, pick a name, and copy the token it gives you. Keep it private.
2. Make sure `ANTHROPIC_API_KEY` is not set in your environment. If it is set, Claude Code bills the API and not your plan.

You do not need git, Python or Claude Code in advance: the one-line installer checks them and installs what is missing. You do not need to look up your chat id either, the installer finds it.

## One command

macOS and Linux, in a terminal:

```
curl -fsSL https://raw.githubusercontent.com/roberto-delfiore/homebrain/main/scripts/get.sh | bash
```

Windows, in PowerShell:

```
irm https://raw.githubusercontent.com/roberto-delfiore/homebrain/main/scripts/get.ps1 | iex
```

It does four things:

1. Finds Python 3.9 or newer. On macOS it uses the system `/usr/bin/python3`; if the command line tools are missing it tells you to run `xcode-select --install`. On Linux it uses `python3` and tells you the package command if there is none. On Windows it installs Python 3.12 for your user only with `winget` when there is no real Python (the Microsoft Store shortcut does not count).
2. Checks for Claude Code. If it is missing it runs the official installer and opens `claude` so you can log in; type `/exit` and the setup goes on.
3. Downloads the project as an archive (no git) into `~/homebrain`, or `%USERPROFILE%\homebrain` on Windows.
4. Starts the guided setup, `install.py`, described below.

Run the same command again to update. Files that are only yours (`.env`, `.env.<name>`, `logs`) are kept, and so is your vault, which lives elsewhere. A folder that is a git clone is left to `git pull`.

Settings for the command, as environment variables: `HOMEBRAIN_DIR` installs somewhere else, `HOMEBRAIN_REF` picks a branch or a tag instead of `main`, `HOMEBRAIN_DRY_RUN=1` prints what it would do and changes nothing, `HOMEBRAIN_LANG=it` or `en` picks the language (otherwise the system one), and `HOMEBRAIN_YES=1` runs it unattended: no question at all, and the guided setup runs with `--yes` (see below for the values it then reads from the environment). On macOS and Linux arguments pass through too: `curl -fsSL .../get.sh | bash -s -- --yes`. On Windows: `$env:HOMEBRAIN_YES = '1'; irm .../get.ps1 | iex`.

## Or from a clone

If you prefer git, or already have the folder:

```
git clone https://github.com/roberto-delfiore/homebrain
cd homebrain
python3 install.py
```

On Windows `py install.py` works too. `./install.sh` still works on macOS and Linux: it calls `install.py`.

## What the guided setup does

It tells you what it is doing at each step:

0. Asks the language, English or Italian ("Language / Lingua"). The default is the system language; press Enter to keep it. It is also the language of your starting vault, of voice notes and of the bot's fixed messages (errors, buttons, `/voice`, `/usage`; profiles inherit it unless their `.env.<name>` sets `LANGUAGE`), and it is saved as `LANGUAGE` in `.env`. `HOMEBRAIN_LANG=it` or `en` sets it without asking.
1. Checks Python and finds `claude` (on PATH, or where its installers put it), then asks it for a one-word reply to check you are logged in (a few tokens on your plan; `SKIP_CLAUDE_CHECK=1` skips it). On Windows it also adds Git for Windows when it is missing, silently and without admin rights: PortableGit from the official git-for-windows releases on GitHub, its SHA-256 checked, unpacked into `%USERPROFILE%\.local\share\homebrain\git` (with `winget` for your user as a fallback; `HOMEBRAIN_GIT=0` skips it). Its `bash.exe` goes into `.env` as `CLAUDE_CODE_GIT_BASH_PATH`. Git is optional: without it Claude Code runs commands with its PowerShell tool (the safety hook covers it too), and only the nightly autosave of the vault is skipped.
2. Asks where the assistant's memory should live, a folder of plain notes (default `~/homebrain-memory`, on Windows `%USERPROFILE%\homebrain-memory`). If the folder does not exist it copies the starting notes there, in your language, and makes it readable only by you. If it exists but has no `CLAUDE.md`, it offers to add the starting files without overwriting anything. If its `CLAUDE.md` or `soul.md` are still the untouched English starting files and you chose another language, it replaces just those with the version in your language and keeps a `.bak` (it asks first, unless you run it with `--yes`).
3. Asks for the bot token (typed hidden) and checks it with Telegram.
4. Shows a link like `https://t.me/<your bot>?start=123456` and a six-digit code. Open the link on your phone and press Start, or send the code to the bot by hand. The installer takes the chat id from the message with the code and ignores any other. Waiting times out after three minutes.
5. Does not ask for a name for your assistant: it introduces itself in the first chat and the two of you choose one together.
6. Looks for voice transcription (`ffmpeg` and `whisper-cli`). It is optional; see Voice below.
7. Offers the browser (Claude in Chrome): checks Chrome, opens the extension page and waits while you add it and log in, then sets `BROWSER=1`. Optional, see [browser.md](browser.md).
   It also offers, each one optional and skippable: a long-lived login (`claude setup-token`, one year: you paste the token hidden, it goes in `.env` as `CLAUDE_CODE_OAUTH_TOKEN`, and a reminder is scheduled a month before it expires; it avoids the occasional "Not logged in" when many runs start at once); Gmail, Google Calendar and Google Drive (it opens the claude.ai connectors page, https://claude.ai/customize/connectors, and checks with `claude mcp list`; mail is drafts only, a draft leaves when you press Send); keeping the computer awake (macOS: a `caffeinate -s` LaunchAgent; Windows: `powercfg /change standby-timeout-ac 0`, or where the setting is; Linux: what to set); and two starter routines in your language, a morning check on weekdays at 7:00 and a summary on Monday at 8:00.
8. Writes `.env`, readable only by you, with a `.env.bak` copy of the previous one. Lines you added by hand are kept. It also writes `.agent/telegram/scheduled.json` in the vault if you don't have one.
9. Starts the bot as a background service that comes back at every login, schedules the nightly tidy-up, the reflection heartbeat, the weekly review and the chores, and sends a test message to your chat.

The background service depends on the system:

| System | Service | Where |
|---|---|---|
| macOS | launchd LaunchAgents `local.homebrain.*` | `~/Library/LaunchAgents` |
| Linux | systemd user units and timers `homebrain-*` | `~/.config/systemd/user` |
| Windows | Task Scheduler tasks `local.homebrain.*`, hidden, at logon | Task Scheduler Library |

On Linux the bot runs while you are logged in. To keep it running after you log out, run `loginctl enable-linger $USER` once. Where systemd user services are not available (some containers, WSL without systemd) the installer says so and prints the command to start the bot by hand.

You can run the installer again at any time. It keeps your vault and your schedule, and reuses the values already in `.env` without asking again. To change one, edit `.env`, or delete that line and run the installer again.

Independently of that step, the bot holds the computer awake while it runs and the computer is on power, changing no setting and needing no admin rights: on Windows with `SetThreadExecutionState` (released on battery, checked every 5 minutes; "sleep: never" alone is not enough on Modern Standby laptops), on Linux with `systemd-inhibit --what=idle:sleep` when it exists, on macOS with `caffeinate -s -w <pid>` (the same as the optional LaunchAgent, but only while the bot lives). A closed lid or the power button still put the computer to sleep. `KEEP_AWAKE=off` in `.env` turns it off.

If the bot is stopped while it works on a message (a restart, a crash, sleep), the message is kept in `.agent/telegram/pending.json` and answered at the next start. If it stops again on the same message, the message is dropped with an apology in the chat and a line in `errors.log`, so it cannot loop.

For an unattended install (`--yes`) the optional steps follow environment variables: `HOMEBRAIN_BROWSER=0` leaves the browser off (on by default when Chrome is installed), `CLAUDE_CODE_OAUTH_TOKEN` is used as the long-lived login, `HOMEBRAIN_CONNECTORS=1` says the Google connectors are connected, `HOMEBRAIN_AWAKE=1` keeps the computer awake, `HOMEBRAIN_ROUTINES=0` skips the starter routines (on by default).

Options: `--no-service` does everything except the background service, so you can run the bot by hand with the command it prints (stop it with Ctrl-C). `--yes` accepts the defaults and reads values such as `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` and `VAULT_DIR` from the environment. `--help` lists the options and commands.

## Check that it works

Send "hello" to your bot. A reply in a few seconds means everything is connected. Then try something the guard should stop. Ask it to email someone: it writes a draft and you get a Send button. Nothing leaves until you press it.

If nothing arrives, look at two places. `logs/bot.err.log` inside the install folder has what the service caught (a crash at startup, a missing setting). `errors.log` and `runs.log` in `.agent/telegram/` inside your vault have what the bot itself noticed: Telegram errors, a `claude` that did not answer, each run with its token count.

Then check that the service runs:

- macOS: `launchctl print gui/$(id -u)/local.homebrain.bot | grep state` should say `running`.
- Linux: `systemctl --user status homebrain-bot`.
- Windows: `schtasks /Query /TN local.homebrain.bot` should say `Running`.

The usual causes are a `claude` the service cannot find (set `CLAUDE_BIN` in `.env` to the full path) and a login that expired (run `claude` in a terminal again).

## Make it yours

Open the vault and edit `CLAUDE.md`. It is the file Claude reads on every run: put in who you are, which folders hold what, and how you want answers. `soul.md` is the tone of the assistant. Both start neutral, in the language you chose, with no name: the assistant asks your name and picks its own with you in the first chat, and fills the notes from what you tell it.

The morning message and the weekly review are prompts in `.agent/prompts/morning.md` and `weekly.md`, and their times are in `scheduled.json`. Change the text or the hours freely.

Keep your real vault in a private git repository of its own. Do not commit it to a fork of this project.

## Voice

Voice is optional. Without it the bot reads and answers text, and a voice note gets a short explanation instead of a transcript.

To understand voice notes the bot needs `ffmpeg`, `whisper-cli` (whisper.cpp) and a model file, and the setup installs them for you (with `--yes` too, unless `HOMEBRAIN_VOICE=0`). On macOS it runs `brew install whisper-cpp ffmpeg`. On Windows it installs ffmpeg with `winget` (Gyan.FFmpeg) and unpacks the official whisper.cpp release (`whisper-bin-x64.zip`) into `%USERPROFILE%\.local\share\homebrain\whisper` (not `%LOCALAPPDATA%`: from the terminal of a packaged app, writes there stay private to that app and the bot would not see them). On Linux it installs ffmpeg with the package manager when `sudo` works without a password (otherwise it prints the command to run), and takes whisper.cpp from the release (`whisper-bin-ubuntu-x64.tar.gz`, into `~/.local/share/homebrain/whisper`) or builds it with `cmake` when that build does not run on your system. Then it downloads the model into `~/.cache/whisper/` (`https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small-q5_1.bin`) and writes `TOOLBIN`, `WHISPER_MODEL` and `WHISPER_LANG` in `.env`. `WHISPER_LANG` follows the language chosen at the start, unless you set `WHISPER_LANG` in the environment for that run.

For the voice of the answers it installs Piper (offline neural speech, no admin rights): `pip install piper-tts` into a virtual environment in `~/.local/share/homebrain/piper/venv` (on Windows `%USERPROFILE%\.local\share\homebrain\piper`). Where pip fails, Windows and Linux fall back to the standalone build of rhasspy/piper 2023.11.14-2. A piper already on the computer (`PIPER_BIN`, `piper` on PATH, `~/.local/bin/piper` from pipx) is reused. Then it downloads one voice for your language from Hugging Face `rhasspy/piper-voices`, checked against its md5 (`it_IT-serena-medium` for Italian, `en_US-lessac-medium` for English), and writes `TTS_VOICE` (`piper:it_IT-serena-medium/1.15` or `piper:en_US-lessac-medium/1.05`), `PIPER_BIN` and `PIPER_MODELS` in `.env`. A `TTS_VOICE` you already had is kept. If Piper cannot be installed the system voice stays and the installer says so. `HOMEBRAIN_VOICE=0` skips this as well.

To answer with a voice note it uses the system voice: `say` on macOS, the Windows speech engine, and `espeak-ng` on Linux if it is installed. Piper works everywhere. Send `/voice` to the bot to change the voice. More in [voice.md](voice.md).

## Restart, stop, remove

Restart after changing `.env`:

```
python3 install.py restart
```

`python3 install.py uninstall` stops the bot and removes every service of this install, profiles included. Your `.env`, logs and vault stay where they are. `./uninstall.sh` does the same.

## Updating

The installed version is in `VERSION`, shown by `/version` and in the "started" line of `logs/bot.out.log`. Updates are automatic by default, like Claude Code's, and nobody is ever asked to judge code: a version is installed only when it is signed by the project and passes a safety check, otherwise it is skipped and the next one is tried.

Once a day, from 10 in the morning, the owner's bot reads `VERSION` on main (`https://raw.githubusercontent.com/roberto-delfiore/homebrain/main/VERSION`, no token). When it is newer, and the bot is idle and the plan usage is not high (5 hours under 80%, the week not near its end; otherwise it tries again an hour later), it checks the new version in this order:

1. Local changes: The install must match the signed `release/MANIFEST` of its own version. Files edited here (by you or by the agent from the chat), a fork or a development copy without a manifest: no automatic update, one short note, your changes are never overwritten. A git clone with uncommitted changes is treated the same way.
2. Signature: The new code (the zip of tag `vX.Y.Z`, or for a git clone the fetched upstream commit) must carry `release/MANIFEST` signed with `ssh-keygen -Y sign -n homebrain-release`, verified with `release/allowed_signers` of the version you have now, never with the key inside the download. Every file must match its sha256 in the manifest: none missing, none extra, the version as announced. A new key reaches you only inside an update signed with the old one. No `ssh-keygen` (it ships with macOS, Linux and Windows 10+), no real key in `allowed_signers` yet, a bad signature or a changed file: never installed.
3. Sensitive changes: Simple rules on the difference with your code flag changes to the guard hook, settings and permission files or the updater itself, new network hosts (allowed: the project on GitHub, `api.telegram.org`, `huggingface.co` and the hosts the code already uses), new reads of `.env` or tokens, download commands (`curl`, `wget`, PowerShell), `eval`/`exec`/`base64`, deletions and binary files. Each flag must be declared in the signed manifest (`sensitive` lines, written by the release script and confirmed by the person who signs); an undeclared one skips the version.
4. Review: A model (`UPDATE_REVIEW_MODEL`, default `sonnet`) with no tools, no MCP servers, no settings or hooks, in an empty folder and without the bot token, reads the diff as untrusted data and answers SAFE or UNSAFE. UNSAFE, no clear answer, an error or a timeout skip the version. Its SAFE never overrides a flag. A diff larger than 60,000 characters is not reviewed: the signature is the trust anchor.

A skipped version is written to `logs/errors.log` (in the vault's `.agent/telegram`) and the chat gets at most one short line about it. When everything passes, the bot installs:

1. in a git clone `git merge --ff-only` of exactly the checked commit, compiles and self-checks, and goes back with `git reset --keep` if the check fails;
2. otherwise the very zip it checked is unpacked into a folder next to the install, every `.py` compiled, the new listener started once with `--selftest` and your current `.env`; the current code is copied to `<install>-backup-<old version>`, then the new files over the install. Files that are not in the release are never touched: `.env`, `.env.<name>`, `logs`, anything you added;
3. the profiles' bots restart through their services and the bot exits, so its own service starts the new code. After the restart every assistant, those of the profiles too, tells its person in a couple of sentences, in its own words, what it learned (from `CHANGELOG.md`, in their language; also after a `git pull`); if that run fails it says "Updated to version X.Y.Z".

If any step fails, the old version stays and the chat says why. A bot started by hand (not as a service) stops after an update: start it again. On Windows the small task wrapper (`automations/service.py run`) keeps running the old copy of itself until the next logon or `install.py restart`.

Modes: `AUTO_UPDATE` in `.env`: `on` (default) as above; `notify` runs the same checks but only tells you once that a verified version is ready, `/update` installs it; `off` checks nothing by itself. `/update` always checks on demand with the same rules. From the chat, `/updates on|notify|off` changes the mode (kept in the bot's state folder, it wins over `.env`; the bot answers it without a model run) and `/updates` says the current one. The installer never asks: it uses the default, or `HOMEBRAIN_AUTO_UPDATE=notify|off` for an unattended install.

Forks and test servers: The update source and its signer belong together. A fork sets its own `UPDATE_URL` and ships its own `release/allowed_signers` (signing its releases with `scripts/sign_release.py`), or sets `AUTO_UPDATE=off`. `UPDATE_URL` points the check and the downloads to another server, for example one on your network serving `VERSION`, `CHANGELOG.md` and `homebrain-X.Y.Z.zip`; only together with such a server, `UPDATE_SIGNERS=<path>` names a test key file instead of `release/allowed_signers`. It is ignored for the real source, so it cannot weaken a normal install. How releases are signed and how to verify one by hand: [release.md](release.md).

## Add another person

A partner or a parent can have their own assistant on the same install, with a bot, a memory and permissions of their own: `python3 install.py add-profile ana`. It asks what they may use of your vault, whether sending and paying ask them or are denied, and for their own bot token, then starts their bot. `python3 install.py remove-profile ana` stops it. See [profiles.md](profiles.md).

## Run the tests

```
make test
```

It compiles the scripts, checks the shell scripts and runs all tests against a fake `claude` and fake service managers. No network and no token.
