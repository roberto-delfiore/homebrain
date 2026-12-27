# Profiles: more people on one install

A profile is another person using the same install: their own Telegram bot, their own chat, their own memory, their own soul and their own permissions. The owner is whoever ran `python3 install.py`, and you can add more than one profile. Each profile is one more small process, so a profile that nobody writes to costs nothing.

Read [terms.md](terms.md) first. Every profile uses the Claude login of the computer it runs on, and a plan is meant for one person, so several people on one plan may not fit the terms. Check that before you add anyone; this project does not decide it for you, and nothing here is a reason to share a plan.

## Add one

Run the installer first, then:

```
python3 install.py add-profile ana
```

The name is a lower case word of up to 24 letters, digits, `-` or `_`. The script asks, in this order:

1. What the profile may use of your shared vault: `none`, `read` (the default) or `write`.
2. What happens on sending, buying and paying: `ask` (Yes and No buttons on their own chat, the default) or `deny`.
3. Whether to give them your connected accounts (mail, calendar, drive, browser): `0` (the default) or `1`.
4. Whether their assistant and others may hand work to each other (`HANDOFF`, `0` by default, see [handoffs.md](handoffs.md)).
5. The name they like to be called, and the language of their voice notes.
6. A bot token. Every person needs a bot of their own, made with @BotFather. The script refuses a token that another profile or the owner already uses, because two programs polling one bot steal each other's messages.
7. Their chat id. The person opens a link on their phone and presses Start, the same six-digit code check as the installer.

It then writes `.env.ana` (mode 600), creates their folder in the vault, installs three background services (on macOS the LaunchAgents `local.homebrain.bot.ana`, `local.homebrain.night.ana` and `local.homebrain.reflect.ana`) and sends a test message. Run it again to change an answer: the folder, the soul and the notes stay, and the old settings are saved as `.env.ana.bak`. `python3 install.py remove-profile ana` stops the bot and deletes `.env.ana`, and leaves their notes where they are. `python3 install.py uninstall` stops every profile too.

Run the bot by hand with `/usr/bin/python3 -I bot/telegram_listener.py --profile ana` (or `AGENT_PROFILE=ana`), the tidy-up with `automations/night.py --profile ana` and the heartbeat with `automations/reflect.py --profile ana`.

## What a profile has of its own

Their folder is `.agent/profiles/<name>/` inside the vault, laid out like a small vault:

```
soul.md                       their assistant's character, copied from vault/.agent/profile_template
CLAUDE.md                     their rules and the table of their notes
00_inbox/ 01_wiki/            their notes, photos and files they send (00_inbox/telegram)
.agent/memory.md              free-form notes added to every new session (optional)
.agent/prompts/chat.md        their own instructions (optional, the shared ones are used until it exists)
.agent/telegram/              chat history, session, diary, thread, commitments, notebook, schedule, logs, voice
.agent/friction.md            friction noted by their nightly tidy-up
```

Claude runs inside that folder, so a relative path is theirs. Their `scheduled.json`, `/voice`, `/new`, `THREAD:` and `REMINDER:` lines, diary and commitments work exactly as for the owner, in their own state folder. The nightly tidy-up (`automations/night.py --profile`) files their facts into their own notes with the same prompt as yours, and is only allowed to touch their folder. Edit their `soul.md` any time, a changed soul starts a fresh session. Each profile has its own reflection heartbeat, notebook and dreams ([character.md](character.md)), with their soul and their chat, and a spontaneous thought goes to their own bot. `REFLECT=off` or `REFLECT_TELL=off` in `.env.<name>` turns it off for that person only.

What they do not have: filler jobs (they spend the owner's spare room in the limits), the daily usage warning, the autosave and backup chores (those copy the whole vault, which contains their folder) and the weekly self-review (it edits prompts and the soul, so the owner does that for a profile by hand).

## What a profile may do

`guard.py` gets the rules from the bot through environment variables, for every tool call that profile makes:

| Setting in `.env.<name>` | Values | Effect |
|---|---|---|
| `PROFILE_VAULT` | `none`, `read`, `write` | Shared vault: nothing but their folder, readable, or readable and editable. Reads and edits of their own folder are always free. |
| `PROFILE_ACTIONS` | `ask`, `deny` | Send, purchase and payment: Yes and No on their own chat, or never. |
| `PROFILE_MCP` | `0`, `1` | The mail, calendar, drive and browser connected to the owner's Claude. Off by default: they would be the owner's accounts. |
| `PROFILE_BROWSER` | `0`, `1` | The browser alone (with `BROWSER=1` in `.env`), without mail, calendar and drive tools. The owner's webmail address is refused, but whatever else that browser is logged in to stays reachable: the owner's calendar, drive and open tabs included. Payments, orders and sends ask for a Yes on their chat. |
| `PROFILE_DESKTOP` | `0`, `1` | May put a copy of a document, picture, video, sound or 3D model of their own folder on the computer's desktop, through `bot/desktop.py`. Nothing there is replaced or deleted, and programs and scripts are not copied. |
| `PROFILE_PRINT` | `0`, `1` | May print one PDF or image (any size, inside their own folder) on the computer's default printer, through `bot/printer.py` ([printing](printing.md)). Nothing else can reach the printer. |
| `PROFILE_SCRIPTS` | `0`, `1` | May run the Python scripts its assistant writes (a 3D model, a chart, a calculation), only through `bot/sandbox.py`: macOS itself closes the script in, so it reads only the profile's folder without the hidden ones, writes only in the script's own subfolder, and has no network, no other programs and no tokens. macOS only. |
| `PROFILE_PHOTOS` | `0`, `1` | May search and look at the whole Mac Photos library, read only ([photos](photos.md)). Every photo becomes visible to that person. |
| `PROFILE_MCP_CONFIG` | path | A file outside the vault with the person's own connected servers (`mcpServers`), for example their own mailbox. Sending asks, deleting for ever is refused. |
| `PROFILE_READONLY` (in `.env`) | paths | Notes and folders a profile never changes, even with `PROFILE_VAULT=write`. `CLAUDE.md`, `GEMINI.md`, `AGENTS.md`, `soul*.md`, `.mcp.json` and hidden folders are always read-only. |

A separate Chrome profile for that person (not tested): to keep the owner's accounts out of reach, create a Chrome profile only for them, install the Claude extension there and log in only to their accounts; keep the owner's Chrome profile without the extension, or closed while they use the assistant. The guard cannot tell one Chrome profile from another, so check it on your machine before you rely on it.

Whatever the settings say, a profile cannot reach the owner's private data or anybody else's: `soul.md` and `00_inbox/telegram` of the vault, everything under `.agent/` except its own folder, `.git`, `.env*` files, `*.local.*` files, and other profiles' folders. It cannot run `git` (the history holds every note) and it cannot search a folder that contains private data, such as the vault root or the home folder: it searches a folder like `01_wiki` or its own. Outside the vault it can read system files and download to `/tmp`, but not read your home folder or write outside the vault. Paths are resolved first, so `../`, `~` and symbolic links do not get around it.

If your vault holds other private folders, for example the chats of the assistant you used before, list them in `PROFILE_PRIVATE` in `.env` (comma separated, relative to the vault): they are closed to every profile like `.agent`, and stay open to you.

When something is denied, the agent is told why and says so. The prompt of a profile also says where its folder is, where the shared vault is and what it may do, so it does not waste turns on denied paths.

Settings that are not there, or not one of the listed values, mean the strict choice: `none` for the vault, `deny` for actions, `0` for connected accounts. `install.py add-profile` writes `read`, `ask` and `0` unless you answer otherwise. The bot itself reads these settings and the guard reads what the bot passes, so a profile cannot change its own rules: `.env.<name>`, the bot and the guard are all protected from edits by chat.

## Handoffs

The assistants of two people can pass work, messages, voice notes and photos to each other's chat, if both opted in with `HANDOFF=1`. See [handoffs.md](handoffs.md).

## Limits, shared

A subscription has one set of limits, so every profile reads and writes the owner's usage files. The model switch, the weekly pace and the pause of the nightly tidy-up when the week is critical apply to everybody. Every run is recorded in the owner's ledger with the profile's name. The owner's `/usage` shows the whole subscription and adds a line "By person". A profile's `/usage` shows only its own runs plus the limits.

If one person uses most of the plan, you see it there, and can change `BACKGROUND_MODEL` or `CLAUDE_MODEL` in their `.env.<name>` (a profile can have its own model, voice and language: any setting you put in its file wins over `.env`).

## Honest limits

- This is the same kind of safety net as the rest of `guard.py`: it reads paths in tool calls and shell commands. That is why a profile cannot run scripts or inline code (`python3 -c`, `perl -e`, `bash file.sh`, `osascript`, `awk`, `jq`; only the bot's memory search, and with `PROFILE_SCRIPTS=1` its own scripts closed in by macOS) and cannot write a path with a variable or a wildcard (`$D/notes`, `.agen?/`): those could open files the guard never sees. Some roundabout way may still exist. For a person you do not fully trust, use `PROFILE_VAULT=none`, `PROFILE_ACTIONS=deny` and keep anything private out of the folders they can name. For someone you trust, such as a family member, it is a reasonable level.
- The `CLAUDE.md` at the root of the vault, your own `~/.claude/CLAUDE.md` and your Claude Code memory are not loaded into a profile's sessions: rules a profile needs go in its own `CLAUDE.md` or `chat.md`. With `PROFILE_VAULT=read` or `write` the vault's `CLAUDE.md` can still be opened like any other shared note, so keep personal facts out of it.
- Telegram is not end-to-end encrypted, and the messages of every profile go to Anthropic, as for the owner.
- The profile's bot, its nightly tidy-up and your own session all use the same plan. Three people chatting at once means a faster week.
- A profile can have its own extensions only through the shared `.agent/extensions/`: they load for everybody, and read `bot.PROFILE` to tell who is talking.

## First meeting

A new assistant has no name. When the person presses Start, or writes for the first time, it introduces itself, asks how they like to be called and whether they want to name it or hear two or three ideas, and they choose together. The name goes on Telegram and into the soul (`NAME_SET:`), then it asks who else in the family has an assistant here, so the assistants can say hello to each other (handoffs, only after a yes). An install that already has a name sets `ASSISTANT_NAME=` and skips all this.
