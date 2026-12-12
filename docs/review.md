# How changes are reviewed

This project runs on a computer that holds someone's notes, mail and accounts, so every change goes through the same steps before it counts as done.

1. Independent reviewers in parallel. Three or more reviewers read the diff, each with one lens and without seeing the others' conclusions: correctness, security (as an attacker), simplicity and the first-time installer. A finding comes with a file, a line and a concrete scenario.
2. Verification before fixing. Each finding is confirmed with a reproduction (a test, a snippet, a command) or dropped. Plausible but unproven findings are written down, not silently fixed or ignored.
3. Red teaming. An adversarial pass tries to make the bot misbehave: prompt injection from email, web pages, files and voice notes, messages from chats that are not allowed, reading another profile's memory, skipping the Yes/No confirmations, resetting limits from the chat. Every attack that worked becomes a test that stays in the suite (for example `TestRedTeam` in `tests/test_handoffs.py`).
4. Tests as the bar. Nothing is "done" until `make test` and the privacy scan pass. What could not be tried for real (Telegram, a real `claude`, launchd) is said in the commit and in the docs.

## Example: handoffs

The first review of [handoffs](handoffs.md) found, among others: a handoff body could forge lines of the other person's chat history; a profile could write as the owner's own assistant; `.LOCAL.` and `00_Inbox` slipped past the photo rules on case-insensitive disks; the daily cap's log could be deleted from the chat; a recipient in the middle of a conversation did not see the handoff. All were reproduced, fixed and turned into tests.
