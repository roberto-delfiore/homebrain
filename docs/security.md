# Security and privacy

This page says what the project protects against, what it does not, and what stays on your machine.

## What runs where

Everything runs on your computer except two things. The text of your messages and what Claude reads from your vault go to Anthropic, exactly as if you had used Claude Code in a terminal. And the messages travel through Telegram, which can read them: Telegram bots do not use end-to-end encryption. Do not put anything in a chat that you would not want Telegram to hold. Voice notes are transcribed locally, the audio is not sent to a speech service.

## Who can talk to the bot

Each bot accepts messages from one chat id and ignores everything else, including button presses from other chats. The owner's id and bot token live in `.env`, and a profile's in `.env.<name>`, which the installer sets to mode 600 (your user only, also when the file already existed) and which git ignores. If you think the token leaked, revoke it with @BotFather (`/revoke`) and run `python3 install.py` again.

To learn your chat id, the installer shows a six-digit code and waits for a private message that contains it. Without the code, anyone who guessed the bot's name and wrote to it during those three minutes would have become its owner.

The bot runs with umask 077, so the chat history (`.agent/telegram/chat.jsonl`), its logs and the photos and files you send are readable by your user only. A vault created by the installer is mode 700.

## The guard hook

`hooks/guard.py` runs before every tool call that the bot's Claude sessions make. Each call is put into a category by what it does:

| Category | Examples | Result |
|---|---|---|
| send | sending an email, posting a message | Yes/No on Telegram |
| purchase, payment | final click on a checkout or payment page | Yes/No on Telegram |
| config | editing `guard.py` and the scripts of the bot and the automations (`telegram_listener.py`, `memory.py`, `usage.py`, `night.py`, `chores.py`, `reflect.py`, `review.py`, `mailwatch.py` and the like), the LaunchAgent plists, `.claude/settings*.json`, `.env`, the bot's `approvals/` folder, `pending_send.json` and the `.agent/extensions/` folder | denied |
| exfiltration | `scp`, `ssh`, `curl` with data, creating a gist | denied |
| catastrophic | `sudo`, `rm -rf` of the home or the vault, `mkfs`, `dd` to a device | denied |
| unparsed | a shell command the hook cannot split into words, for example with unbalanced quotes | denied |
| everything else | reading, searching, editing notes | allowed |

If you do not answer a Yes/No prompt within five minutes, the answer is no. When the question came from a background job, the job stops and its reply carries a button to take it up again, for a day; that tap is not a Yes, the question comes again before the last step. If the Telegram variables are missing, the hook answers "ask" and Claude Code falls back to its own prompt. The denied categories are not offered as a button on purpose: a Yes you tap at 2 a.m. without reading is worth little, so those things are done by you at the keyboard.

The bot's own code is in the config list because it decides which hook and which tools each `claude` run gets. An agent that could edit it could start itself without the guard. You can still edit it by hand: the bot notices, checks that it compiles and restarts. The approval files are in the list because the Yes/No answer is a small file on disk, and a session that could write it could approve its own request.

The hook reads each shell command the way the shell would, as far as it can: a new line or `;` starts a new command, `$(...)` and backticks are checked even inside double quotes, `bash -c` and `bash -lc` strings and heredocs fed to a shell are checked as commands, wrappers such as `env`, `nohup`, `timeout` and `xargs` are skipped, and curl options glued to their value (`-d@file`, `-XPOST`) count.

On Windows, Claude Code runs commands with its PowerShell tool when Git for Windows is missing (and often even when it is there). The hook classifies those commands with the same policy as bash: the same deletions, uploads, secrets and protected files are blocked or asked about, so Git is not needed for safety.

### What it does not do

It is a safety net against mistakes and against an agent that has been talked into something, not a sandbox. Two habits make it stronger: keep the agent's own Claude Code permissions narrow, and do not give it tools you would not want it to use. These are the gaps I know about and could not close without a real sandbox:

- Code the agent writes and runs is not inspected. `python3 -c`, `node -e`, `osascript`, or a script saved to a file and then run can read any file, open network connections or rewrite the guard. The hook only sees the command line.
- Data can leave in a URL. A plain `curl https://example.com/?q=...` is a GET and is allowed, and so is opening a page in the browser.
- `git push` is allowed, because pushing the vault to your own private remote is normal. A misled agent could add a remote first.
- Deleting by other means than `rm -r` is not caught: `find ~ -delete`, a Python `shutil.rmtree`. Your vault is in git and should have a backup.
- Browser clicks are only asked about when the agent labels them as final (`FINAL:` in the action summary). The chat prompt tells it to, but a misled agent might not. That is why the browser is off unless you set `BROWSER=1` in `.env` (and, for a profile, `PROFILE_MCP=1` too).
- Clicks that confirm or complete something (check-in, booking, form, payment, order) are also caught by their words (`conferma`, `confirm`, `prenota`, `book`...). Such a click inside a `browser_batch` is refused: the agent must look at the page first and make that one click alone, so you approve something it has seen.
- The Yes/No question comes in your language (`WHISPER_LANG`), with the agent's own summary of the click. Each question has its own files in `approvals/` (`<id>.pending`, `<id>.answer`, written in one go): a tap on an old question, or a second tap, never answers another question, and the buttons go away after the first tap.
- MCP tools are judged by their name. A tool called `create_thing` that sends mail goes through.
- The agent can read `TELEGRAM_BOT_TOKEN` from its environment, because the hook needs it to send the Yes/No buttons. With it, it could message you through the bot or read pending updates. It cannot message strangers who never wrote to your bot.
- `PHOTO:` and `FILE:` lines can send any file your user can read, but only to your own chat. `EXTRA_RULES` (below) can hold back the ones you choose.
- The agent can edit `.agent/telegram/scheduled.json` (that is how reminders work), so a misled session can plant a prompt that runs later. It still goes through the same guard.
- Your messages are passed to `claude` as a command-line argument, so other users logged in to the same Mac can see them with `ps`. On a personal Mac with one account this does not matter.

`OFF_LIMITS` in `.env` lists folders that no session may name, for you and for every profile, written out, with `~` or with `$HOME`: a second copy of your notes, a folder with keys. Every file under `~/Library/LaunchAgents/` is protected from edits by chat, because a LaunchAgent runs its program at login, outside the guard.

`EXTRA_RULES` in `.env` points to a Python file of your own with `decide(tool, inp, cwd, profile)`, called after the guard for every chat, profile and night run (`profile` is the profile's name, or `None` for you). It may only add a refusal (`"deny"`) or a Yes/No question (`"send"`, `"purchase"`, `"payment"`), never allow what the guard refuses; there is still one question, not two. Useful when you move from an assistant with rules of its own and nothing may become looser. The file is protected like the guard, and a missing or broken file refuses every call. The same function decides on the files of `PHOTO:` and `FILE:` lines, with the tool name `SendFile` and the path in `file_path`: there any answer but `None` keeps the file on the computer, and the reason goes to `errors.log`.

## Automations that change the agent itself

The weekly self-review (`automations/review.py`, see [character.md](character.md)) runs under the guard with file tools. Its prompt allows a few small edits to `.agent/prompts/*.md` and to the tone in `soul.md`, plus its own files (lessons, ideas, friction, summary). It cannot edit code: the scripts of the bot and the automations and their LaunchAgents are in the config list above, for the review as for the chat. Its edits land in your vault, so the nightly autosave keeps them in git, where you can read and revert them. Ideas it proposes wait for your "yes" in the chat, and even then nothing builds them by itself: an agent that rewrites its own code could also remove the guard.

The reflection heartbeat (`automations/reflect.py`) runs with no tools at all. It only returns text: a notebook entry, a commitment, or at most one message a day to your own chat.

## Updates

Updates are automatic by default (`/updates notify` or `/updates off` in the chat, or `AUTO_UPDATE` in `.env`, to opt out). The trust anchor is the signature: a version is installed only if its `release/MANIFEST` is signed with the project's key, checked with `release/allowed_signers` of the version you already have, and every file matches its hash. So a compromised GitHub account or download server is not enough to push code to you; the private key is. On top of that, simple rules flag sensitive changes that the signed manifest must declare, and a model with no tools reads the diff and can veto it. Be honest about the limits: the review is a safety net, not a guarantee (a model can miss things or be misled), the rules catch only obvious patterns, and a stolen signing key would defeat everything. Nobody is asked to judge code: a version that fails a check is skipped, logged and the next one is tried. Installs edited by hand or from the chat, forks and development copies are never updated automatically. Details: [install.md](install.md#updating); how to verify a release yourself: [release.md](release.md).

Post-quantum: release signatures use Ed25519 through `ssh-keygen`, which is not post-quantum. For signatures the risk is a forgery at the moment an install checks an update, not "harvest now, decrypt later": what was installed in the past stays safe. When post-quantum signatures (ML-DSA or SLH-DSA, FIPS 204/205) ship in the standard tools of macOS, Windows and Linux, a release signed with the current key will switch to a double signature (Ed25519 plus post-quantum) through the key-rotation path, with no manual step for installs.

## Profiles

A profile is another person on the same install (see [profiles.md](profiles.md)). The guard gives their sessions extra rules: no `git`, no reading of the owner's notes, `soul.md`, `.agent/` or other profiles' folders, no `.env*` or `*.local.*` files, no search of a folder that contains private data, and, by default, no mail, calendar, drive or browser, because those are the owner's accounts. What they may do in the shared vault (`none`, `read`, `write`) and whether sending and paying ask or are denied are set per profile by the owner, and the settings missing or unclear mean the strict choice. A profile cannot change its own rules: `.env.<name>`, the bot, the guard and the LaunchAgents are denied for edits from chat. Their button presses and Yes or No answers go to their own chat and their own approval files.

The limit is the one of the whole guard: it reads paths in tool calls and shell commands, and a program that builds a path in a roundabout way (Python code opening a file by name) is not stopped. The nightly tidy-up of a profile runs in its own folder with the vault set to `none` and actions denied. The chat history, diary and notes of a profile are in its own folder, mode 700. The owner can read all of it, as the owner of the Mac.

### Handoffs

The assistants of two people can pass things to each other only if both opted in, in settings files a chat cannot edit. The recipient comes from those files, never from the reply text; photos may leave only from the sender's own area and never from private files; there is a daily cap; and what arrives is stored as information, never run. Details in [handoffs.md](handoffs.md).

## Prompt injection

Email, web pages and documents the agent reads can contain text that tries to give it orders. The chat prompt tells Claude that only messages from your chat count as instructions and everything else is data. The guard backs that up for the actions that matter: a misled agent can send or pay only after you press a button, and the direct ways to loosen its own rules are blocked (see the gaps above for the indirect ones). Read the draft before you press Send, every time.

## Your data

The vault contains whatever you put in it, so treat it like the rest of your personal files. Keep it in a private repository. Do not keep passwords, card numbers or full IBANs in it. If you must note one, use a file ending in `.local.md`, which git ignores, and keep that file out of any backup you share.

This repository has a test (`tests/test_repo.py`) that fails if tokens, a `.env` file, personal vault files or bot state are tracked by git. Run `make test` before every commit if you change things here.

## Subscription terms

The bot calls the unmodified `claude` binary that is already logged in on the Mac. It never reads, stores or forwards Claude credentials. Keep it that way: see [terms.md](terms.md) and the sources listed there. Profiles (see above) use that same login, so whether several people on one plan fit its terms is for you to check.

## Reporting a problem

Open an issue and describe the problem without posting tokens, chat ids or real notes. If it is something that should not be public, say so in the issue title and ask for a private channel.
