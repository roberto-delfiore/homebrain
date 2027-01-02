# How it works

The vault is a git repository of markdown files with a `CLAUDE.md` at the root. That file tells Claude where things live (finances in one folder, health in another, an inbox for raw notes) and how you want it to behave. Claude Code reads it on every run, so the rules are the same whether you type in a terminal or send a voice message.

```mermaid
flowchart TD
    phone["Phone (Telegram)"] --> bot["bot/telegram_listener.py"]
    bot -->|voice in| whisper["ffmpeg + whisper.cpp, local"]
    bot --> claude["claude -p, your own login"]
    claude --> vault["Vault: markdown + git"]
    claude --> mcp["MCP tools you already use"]
    claude --> guard{"hooks/guard.py"}
    guard -->|risky| buttons["Yes / No buttons on Telegram"]
    guard -->|safe| run["runs"]
    bot -->|voice out| say["system voice + ffmpeg"]
    sched["scheduled.json"] --> bot
```

The bot is one Python script with no dependencies outside the standard library. It long-polls Telegram, and for each message it runs `claude -p` inside the vault with a chat prompt and the last few exchanges as context. Whatever Claude prints goes back to the chat. A few special lines in the output let it do more than send text:

```
VOICE: text to read aloud         -> sent as a voice message
PHOTO: /path/to/image.jpg         -> sent as a photo
FILE: /path/to/document.pdf       -> sent as a document
DRAFT_TO_SEND: <draftId> <label>  -> shows a "Send" button for a Gmail draft
BACKGROUND: [key] long task ...   -> starts a background job, reply comes later
REACTION: <emoji>                 -> a reaction on the message you just sent
REMINDER: <when> | <what> [| repeat] -> saved as a scheduled task
THREAD: <topic> | <pending> | <mood>   -> the thread of the moment, restored in the next session
SILENCE                           -> as the whole reply: send nothing (for scheduled checks)
```

The exact rules Claude gets for these lines are in `vault/.agent/prompts/chat.md`. A short reply with two paragraphs arrives as two messages, with "typing..." in between, like a person would write (set `BUBBLES=0` in `.env` to turn that off). If a phone upload or download fails because the network drops, the bot retries, and an attachment that still does not arrive is tried again every two minutes for three hours, so you don't have to send it twice.

If you want a line of your own, add an extension in your vault: see [docs/extensions.md](extensions.md).

## The approval hook

This is the part that lets me leave it running. Reading files, searching and editing notes go through without asking. Sending something to other people or paying (an email, a click that pays or confirms something in the browser) is paused, and the bot sends you a message with Yes and No buttons. If you don't answer, the default is no.

A few things are refused without asking: shipping data off the machine (`scp`, `ssh`, `curl` with data), `sudo` or `rm -rf` of the home or the vault, and edits to the hook, the bot's own code, `.claude/settings*.json` or `.env`, so the agent can't simply switch its guardrails off. It is a safety net, not a sandbox: code the agent writes and runs itself is not inspected. Details and the full list of known gaps are in [docs/security.md](security.md), how changes are reviewed in [docs/review.md](review.md).

## Background jobs

If a request will take more than a minute or so (the browser, a form, a booking or check-in, comparing ten quotes), Claude answers right away with one line saying what it is doing and hands the work to a separate `claude -p` process, so the chat stays free and a new message does not cut the job off. Jobs with the same key wait in a queue, because parallel jobs editing the same drafts would overwrite each other; every browser job uses the key `browser`, so only one drives the browser at a time. A job runs in a fresh session and only its outcome comes back to the chat, no screenshots, so the chat session stays small (it also starts afresh once its context passes `SESSION_MAX_TOKENS`, see [usage.md](usage.md)). Each job keeps a progress note on disk, so if it gets cut off it picks up where it stopped. A job that needs something from you (a choice, a code) stops and asks; your answer starts it again from its note. Yes/No buttons for a final click work in jobs too. While it works on a website the job tells you how it goes at real milestones, not at every click ("I'm on the airline site", "Anna done: seat 23C. Now Marco."; `bot/say.py`: plain text, only to your own chat, at most 4 per job, never asked about by the guard). "stop", "fermati" or "aspetta" as a whole message stops the running and queued jobs.

## Voice

Incoming voice messages are transcribed on your computer with whisper.cpp, so the audio never leaves the house. A short answer to a voice note comes back as a voice note, without Claude having to ask for it (`VOICE_REPLY=off` turns that off). Claude can also send one on purpose with a `VOICE:` line, and the computer reads it aloud with its system voice (`say` on macOS, the Windows voices, espeak on Linux) or, if you installed it, Piper.

Whisper is sometimes wrong about names and figures, so the bot asks it how sure it was of each word. The words it doubted are listed next to the transcript, and Claude asks you to confirm the ones that matter before it acts. Names you put in `.agent/vocabulary.txt` are passed to whisper as a spelling hint.

Send `/voice` to see the voices on your computer and `/voice Samantha` to change it, no model run involved. Details in [docs/voice.md](voice.md).

## Browser

With the Claude in Chrome extension the agent can use your own Chrome: look things up, fill in forms, use sites where you are logged in. The installer offers to set it up (opens the extension page, waits while you add it and log in, writes `BROWSER=1`); the agent opens Chrome when it needs it and closes it afterwards only if it opened it. Details in [docs/browser.md](browser.md).

## Printing

The agent can print a PDF or an image on the computer's default printer: a train ticket or a label from a mail attachment, a photo you sent. It runs `bot/printer.py` with the file and then asks you if it came out. Details in [docs/printing.md](printing.md).

On a Mac, with `PHOTOS=1` in `.env`, the night tidy-up keeps a text index of the Photos library, so the agent can find "the photo of the car insurance" and send it. Details in [docs/photos.md](photos.md). The full install options are in [docs/install.md](install.md).

## Scheduled tasks

They live in a small JSON file, `.agent/telegram/scheduled.json` inside the vault. At the given time the bot feeds the text to Claude as if you had written it. You can also just ask in the chat ("remind me on Friday at 9 to call the plumber"): Claude adds the entry with a `REMINDER:` line. I use this for a morning summary, a weekly review on Mondays, and small chores like "check if the electrician replied". The example schedule ships with the first two.

## Memory

A chat that forgets everything after two hours is not an assistant. Three things fix that, all plain files in `.agent/telegram/` inside the vault (git ignores them):

- Every night at 23:00 `automations/night.py` reads the day's exchanges and gives them to one headless Claude session. It files lasting facts into the right notes, fixes notes that the chat got wrong, writes the day into `diary.md` (with week and month summaries) and lists the promises the agent made in `commitments.md`. With no new exchanges it exits without calling the model.
- A new conversation starts with the diary, the thread of the moment (the agent writes it itself with a `THREAD:` line) and the open commitments (the 15 nearest by date; a late one stays for 14 days), so a restart loses nothing.
- `python3 bot/memory.py search "words"` is a full text search (SQLite FTS5, no embeddings, no extra install) over past chats, the diary and every note in the vault. Claude runs it when you ask about something old.

## Character

The agent also thinks a little on its own. Once an hour, when something new happened or a few hours have passed, `automations/reflect.py` gives a small call with no tools the soul, the diary and the latest chat, and writes 2 to 4 sentences in a notebook that the next session reads back. Twice a week the night writes a dream there, mixing old memories from the diary. On the last day of the month it rereads the diary and writes a month summary. A thought that really matters can reach you on Telegram, at most once a day and never in work hours.

On Monday morning `automations/review.py` looks back at the week: the friction noted each night, the errors, the tone. It may fix up to 3 prompts and touch the soul twice, writes lessons, proposes at least one idea in `.agent/ideas.md` and sends you five lines. You approve ideas with "yes #N" in the chat. Nothing builds them by itself, and the guard keeps the agent away from its own code. Each piece has its own off switch. Details and costs in [docs/character.md](character.md).

## Small automations

Four chores run without a model and without tokens (`automations/chores.py`, set up by the installer): a nightly git commit of the vault that stops if it finds an IBAN, a tax code or a key in clear text; a nightly copy to a backup folder; an evening message at 19:00 about today's deadlines that are still open (silent when there are none); and a lint of the vault for broken links and forgotten notes. Details in [docs/automations.md](automations.md).

## Mail watch

Optional, off by default: with Gmail connected, `/mail on` makes the assistant look at the new mail once an hour (8:00 to 22:00 by default) with a small Haiku call that can only search, and write to you only about the mail that matters. For a newsletter it asks once, with Yes and No buttons, whether to unsubscribe you; mail is never deleted. Details in [docs/mail.md](mail.md).

## Limits and usage

The weekly limit of your plan is the thing that can stop everything, so the bot watches it. Every 30 minutes it reads `claude -p /usage` (a local command, no tokens) and tells the agent where you stand. When the week is nearly used up, a clearly simple message such as "thanks" goes to Sonnet; the chat stays on your model for anything that matters. Background jobs run on Sonnet by default. Every run is written to a ledger, and `/usage` in the chat shows the last 7 days by source and model. A daily check warns you when usage rises by more than 40%.

The other side of the same idea: when the 5 hour window is about to reset with room to spare, the bot starts one job from a list you write (`.agent/fillers.json`), so the unused room is not wasted. Details and the exact rules are in [docs/usage.md](usage.md).

## Profiles

More people can use the same install. They share the Claude login of the computer, so read [terms.md](terms.md) before you add anyone. `./add-profile.sh ana` gives a person their own Telegram bot, chat, memory, soul and permissions: they can read the shared notes or not, they get Yes and No on their own chat or no actions at all, and your mail and calendar stay off unless you say otherwise. The guard keeps them out of your private notes and out of each other's folders, and the plan limits are shared and counted per person. If you want, their assistant and yours can pass work, messages, voice notes and photos to each other ([docs/handoffs.md](handoffs.md)). Details and honest limits in [docs/profiles.md](profiles.md).

## The soul file

`soul.md` is a page about the assistant's own tone and character, which it updates when you tell it something about the way it talks. It sounds silly. In practice it's the reason the replies stopped reading like a support ticket.

## Why I built it

I wanted an assistant that remembers: what we talked about, what is coming up, where things are written down. Chat apps forget everything between sessions. A plain folder of notes doesn't, and Claude Code is already very good at reading and editing files. The missing piece was reaching it from the phone, so I put a Telegram bot in front of it.

I use it every day.

## Requirements

- macOS: tested, in daily use.
- Windows: experimental, tested on one PC.
- Linux: not tested yet.
- Claude Code installed and logged in with a Pro or Max plan (tested with 2.1.x).
- Python 3.9 or newer.
- A Telegram bot token from @BotFather and your numeric chat id. The installer finds the id for you.
- Optional, for voice: `ffmpeg` and [whisper.cpp](https://github.com/ggml-org/whisper.cpp) with a `small` model. The installer sets both up.

## Your memory stays yours

The memory folder is your private data, and nothing in this repository should ever contain it. The installer copies the starting notes to a folder of your choice, and `.env`, bot state and anything named `*.local.md` are ignored by git. `tests/test_repo.py` fails if personal files or tokens end up tracked. Keep your real vault in its own private repository, not in a clone of this one.

## Repository layout

```
bot/            Telegram listener, memory (diary, thread, commitments, notebook, search), limits and filler jobs
hooks/          approval hook for risky tool calls, with tests
tests/          tests for the bot, the automations and the repo itself, plus a fake claude
scripts/        test.sh, what `make test` runs
vault/          starting memory: CLAUDE.md, soul.md and almost empty notes (vault-it/: the Italian files)
automations/    example schedule, background services (launchd, systemd, Task Scheduler), nightly memory tidy-up, reflection heartbeat, weekly self-review, mail watch, chores (autosave, backup, heartbeat, lint), installer helper
docs/           install guide, security notes, profiles, character, extensions, limits and usage
install.py      guided setup on macOS, Linux and Windows (add-profile, restart, uninstall)
install.sh      same as python3 install.py
add-profile.sh  same as python3 install.py add-profile: a family profile (own bot, memory and permissions)
uninstall.sh    same as python3 install.py uninstall: stops the bot, keeps your notes
.env.example    settings, if you prefer to write .env by hand
```

The tests need no network and no tokens. `make test` runs them against a fake `claude` binary, so a full pass takes a few minutes and costs nothing on your plan.
