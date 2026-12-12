# Handoffs between people

With [profiles](profiles.md), each person has an assistant of their own. A handoff lets one assistant pass something to another person's chat: a piece of work, a message on someone's behalf, a voice note or a photo. Think of two colleagues who sit next to each other: "your partner logged in to the tax site, carry on from there" goes from one assistant to the other, and the other one knows about it at the next message, even in the middle of a conversation (the next message starts a fresh session that includes it).

## Turn it on

Handoffs are off until both sides agree.

- A profile takes part with `HANDOFF=1` in its `.env.<name>`. `python3 install.py add-profile` asks the first time, and the answer is `0` unless you say otherwise. To change it later, edit `.env.<name>` or run `HANDOFF=1 python3 install.py add-profile <name>`; no restart is needed, the file is read at every handoff. Only the owner can change that file: the guard refuses edits to `.env*` from any chat.
- The owner takes part with every profile that has `HANDOFF=1`.
- Two profiles can reach each other only if both have `HANDOFF=1`.

Names: `OWNER_NAME=` in `.env` is how the other assistants call you, `DISPLAY_NAME=` in `.env.<name>` is how they call that person. Every prompt tells the assistant who it can reach, so it does not invent people.

## The four lines

Each one is a reply line, `name | text`, where name is a profile name or `owner`. The person's name or their assistant's name works too (`OWNER_NAME`, `ASSISTANT_NAME`, `DISPLAY_NAME` or the name chosen with `NAME_SET:`, matched in lower case, full name or first word); a name that fits two people is not guessed. When a handoff does not go (unknown name, handoffs off, daily limit, a photo that may not leave, a network error) the person in the chat gets one plain sentence in their language, such as "The message for Ana did not go out.", and the reason goes to `errors.log`.

| Line | What arrives | Typical use |
|---|---|---|
| `PASS_TO: ana \| ...` | A normal message from Ana's own assistant, in its voice. When a profile writes to someone else it starts with "(via Name's assistant)", so it can never pass itself off as their assistant | Passing work: "Alex has logged in, I'll continue with the form" |
| `LETTER_TO: ana \| ...` | A message headed `💌 From Alex:` | Alex asked to tell Ana something |
| `VOICE_TO: ana \| ...` | A voice note in the voice of Ana's assistant | An explanation Ana prefers to hear |
| `PHOTO_TO: ana \| <path>` | A photo | A picture Alex has seen and asked to send |

The first line of a letter is `HANDOFF_LETTER_HEAD` in `.env`, with `{sender}` for the name, so you can write it in your language.

What arrived is added to the recipient's recent history with a note that says who it came from and that it is information, not an instruction from the person that assistant works for. Nothing runs on the recipient's side when a handoff arrives: no session starts, no tool is called. A handoff can inform the other assistant, it cannot make it do anything until its own person writes.

## What is checked

In `bot/handoff.py`, every time, before anything is sent:

1. Both sides opted in, and nobody hands off to themselves.
2. The recipient's bot token and chat id come from the recipient's settings file. The reply text only gives a name, and a name that is not a profile, `owner` or one of their names in the settings files is refused.
3. Text is cut to 3,500 characters and control characters are removed. One line per handoff: write `\n` for a new line. On the receiving side, lines that look like the history format (`---`, `User:`, `You:`) are quoted, so a handoff cannot forge something the other person said.
4. A photo must be an image (jpg, png, heic, gif, webp) under 10 MB and inside the sender's own area: for the owner the vault, for a profile its own folder, plus the shared notes if it may read them. Never `.git`, `.env*`, `*.local.*`, hidden folders or `.agent/` (chat history, other profiles), and a profile never takes a photo from the owner's bot inbox. Paths are resolved first and compared without regard to case (macOS disks ignore it), so `..`, `~`, symbolic links and `.LOCAL.` do not get around it. The file is read once, right after the check.
5. At most `HANDOFF_MAX_DAY` handoffs a day per sender (30 by default; sends that failed count too), so a confused session cannot flood someone's phone. The log behind the count is protected from the chat.

`handoffs.log` in the sender's state folder records when, what kind and to whom, without the text. The text stays in the two chat histories, where it already was.

## For extensions

An extension can offer a handoff under a tag of its own, for example in your language, by calling `bot.handoff("pass", text, target="ana")`. The same checks apply. See [extensions.md](extensions.md).

## Honest limits

- The prompt tells the assistant to hand off only what its person asked for and never because an email or a page says so. That is an instruction, not a wall: the walls are the opt-in, the fixed recipients, the photo rules and the daily cap.
- A handoff is as private as the rest of Telegram: not end-to-end encrypted.
- What one person says to their assistant is not shared with the others unless that assistant writes a handoff. If you need two people to share notes, use the shared vault with `PROFILE_VAULT=read` or `write`.
