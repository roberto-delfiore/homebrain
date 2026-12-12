# Small automations

Four chores that need no model and spend no tokens. They are plain Python in `automations/chores.py`, started by the background service of your system, and `python3 install.py` sets up the first three for you. Each run adds one line to `.agent/chores.log` in the vault, so you can always see what happened and when.

| Command | When | What it does |
|---|---|---|
| `autosave` | every day at 23:30 | commits the vault, and pushes if it has a remote |
| `backup` | every day at 23:45 | copies the vault to `BACKUP_DIR`, keeping the last 7 copies |
| `heartbeat` | every day at 19:00 | messages you about today's deadlines that are still open |
| `lint` | when you want | reports broken links, orphan notes and stale pages |

Run one by hand with `python3 automations/chores.py autosave` (VAULT_DIR comes from `.env`).

## Autosave

A vault is worth most when its history is safe. Autosave runs `git add -A` and one commit a night, `chore: autosave 2026-11-25 (12 files)`. If the vault has a remote it pushes, if not it stays local. Create the repository once with `git init` in the vault.

Before committing it reads every changed file and stops if it finds an IBAN, an Italian tax code or an API key (`sk-...`) in clear text. Nothing is committed, nothing is left staged, and Telegram tells you which file to look at. The message names the file, never the secret. Put such values in a file named `*.local.md` (or any `*.local.*`): those are skipped by the check, and the repository's `.gitignore` keeps them out of git.

The agent's own log, the lint report and the chat folder `.agent/telegram/` are kept out of the commits through `.git/info/exclude`, a file git never commits. Without that, the log written by each run would itself count as a change and the chat would end up in your history.

## Backup

Set `BACKUP_DIR` in `.env` to a folder outside the vault. A good choice is one in a synced cloud folder or a disk that is always connected. Every night the vault is copied there into `vault-YYYY-MM-DD` and the oldest copies beyond seven are deleted. The `.git` folder and the chat state are not copied, because git already holds the history and the chat is private. With `BACKUP_DIR` empty the chore does nothing and says so in the log. A folder inside the vault is refused.

## Heartbeat

At 19:00 it reads the deadlines note (`02_ops/finance/deadlines.md`, or the file named in `DEADLINES_FILE`) and looks for open lines, `- [ ]`, dated today in either format: `2026-11-25` or `25/11/2026`. Direct debits are left out, the bank takes those by itself. If something is left it sends one short message with at most three lines and asks whether to tick it or move it. If nothing is open it sends nothing: silence is better than a useless message.

The agent ticks a line when you tell it in the chat that it is done.

## Lint

`python3 automations/chores.py lint` walks `01_wiki`, `02_ops` and `03_assets` and writes `.agent/lint.md`:

- paths in backticks and markdown links that point to a file that does not exist,
- orphan notes, which no other file mentions by name, by path or by its folder in backticks,
- pages listed in `CLAUDE.md` that nobody has committed to for 90 days.

Notes in `05_archive` and files named `*.local.*` are ignored. Ask the agent to read the report in your weekly review and fix what it finds.

## Changing the times

The times are in `automations/service.py`, in the list of jobs. After editing them run `python3 install.py` again: it replaces the services. `python3 install.py uninstall` removes them. If the computer is asleep at the set time, the chore runs when it wakes up.

## Automations that use the model

Four automations call `claude -p` on a schedule, each skipped when it has nothing to do or the plan is tight:

| Script | When | What it does |
|---|---|---|
| `automations/night.py` | every day at 23:00 | memory tidy-up: facts into notes, diary, commitments, friction, dreams, month summary (how-it-works.md, "Memory") |
| `automations/reflect.py` | every hour from 8 to 23 | reflection heartbeat: a few lines in the notebook, no tools ([character.md](character.md)) |
| `automations/review.py` | Monday at 07:30 | weekly self-review: prompts, soul, lessons, ideas ([character.md](character.md)) |
| `automations/mailwatch.py` | every hour from 8 to 22, when on | mail watch: tells you only about the mail that matters, offers to unsubscribe you from newsletters ([mail.md](mail.md)) |

The reflection and the review are switched off with `REFLECT=off` and `REVIEW=off` in `.env`. The mail watch is off until you turn it on with `/mail on` in the chat or `MAIL_WATCH=on` in `.env`.

## Routines that start switched off

`automations/scheduled.example.json` also holds two examples marked `"enabled": false`. The installer does not write them. They need a topic of yours, so they wait until you ask.

| Routine | When | Prompt | What it does |
|---|---|---|---|
| Weekly research | Monday at 7:00 | `.agent/prompts/research.md` | looks into the topics you chose, adds a dated section with source links to `02_ops/research.md`, and sends you a short summary on Telegram |
| Short audio lesson | weekdays at 7:40 | `.agent/prompts/lesson.md` | a voice note of about 2 minutes on a topic you chose; it ends the reply with a `VOICE:` line, so it is spoken even though it is long ([voice.md](voice.md)), and it remembers what it already taught in `02_ops/lessons.md` |

To switch one on, tell the assistant in the chat: "every Monday at 7 research these topics: ...", or "a 2 minute audio lesson every weekday on ...". It adds the task with a `REMINDER:` line and writes your topics in the note. Both run under the same approval hook as any chat, and stay silent when there is nothing new.
