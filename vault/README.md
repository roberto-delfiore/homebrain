# Starting memory

This folder is the starting memory of the assistant: a folder of plain markdown notes. The installer copies it to `~/homebrain-memory` (or the folder you choose), in English or Italian, and sets `VAULT_DIR` in `.env` to the copy. Edit the copy, not this folder.

Claude Code reads `CLAUDE.md` on every run. The bot adds `soul.md`, `.agent/prompts/chat.md` and `.agent/memory.md` at the start of every new session. Keep all four short. Everything else is read only when a question needs it.

The agent's own files are in `.agent/`: `ideas.md`, `friction.md` and `lessons.md` are filled by the nightly tidy-up and the weekly self-review (`docs/character.md` in the repository), the chat state is in `.agent/telegram/`.

Folders: `00_inbox` is the scratch pad (the bot also saves photos and files in `00_inbox/telegram`), `01_wiki` holds stable facts, `02_ops` holds things with dates and tasks, `03_assets` points to documents that live elsewhere, `05_archive` is for old material nobody should use.

The notes start almost empty: the assistant fills them from your chats. Delete what you do not need. Do not put passwords or card numbers in them.

The Italian versions of the files that differ are in `vault-it/` in the repository: the installer copies them over these when you choose Italian.
