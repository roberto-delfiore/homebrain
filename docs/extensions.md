# Extensions

The bot does a small set of things on purpose. If you want it to do something only you need, such as logging water for the tomatoes or handing a message to a second script, write an extension instead of editing the bot. Extensions live in your vault, so they are never part of this repository and never get committed here.

## How it works

Put a Python file in `.agent/extensions/` inside your vault. At startup the bot loads every `*.py` file in that folder, in alphabetical order, and skips names that start with an underscore. A file can define `LINES`, a dictionary from a tag to a function:

```python
# .agent/extensions/garden.py
import json, time

def water(value, bot):
    # value is the text after "WATER:" on the reply line
    with open(bot.VAULT + "/garden.jsonl", "a") as f:
        f.write(json.dumps({"t": time.time(), "what": value}) + "\n")
    return "Noted in the garden log: " + value

LINES = {"WATER:": water}
```

When Claude ends a reply with a line like `WATER: tomatoes`, the bot removes the line from the message, calls `water("tomatoes", bot)` and, because the function returned a string, adds that string to the end of the reply. Return nothing to stay quiet.

You have to tell Claude the line exists, or it will never write it. Add a sentence to `.agent/prompts/chat.md`, in the list of special reply lines.

## What a handler receives

The second argument is the bot module itself, so a handler can use anything in it: `bot.send(text)`, `bot.send_file(path, photo=True)`, `bot.VAULT`, `bot.STATE`, `bot.log(name, line)`. Tags must be upper case and end with a colon, and they must not clash with the built in ones (`VOICE:`, `PHOTO:`, `FILE:`, `DRAFT_TO_SEND:`, `BACKGROUND:`, `REACTION:`, `REMINDER:`, `THREAD:`, `NAME_SET:`, `VOICE_SET:`, `CALL_ME:`, `PASS_TO:`, `LETTER_TO:`, `VOICE_TO:`, `PHOTO_TO:`, among others), which are handled first. A handler can also call `bot.handoff(kind, text, target=name)`, with kind `pass`, `letter`, `voice` or `photo`, to offer a handoff under a tag of its own; the same checks apply ([handoffs.md](handoffs.md)).

## Failures

A file that does not import is skipped and the reason goes to `.agent/telegram/errors.log`. A handler that raises is logged and the rest of the reply is delivered as usual. Nothing in an extension can stop the bot from answering.

## Safety

Extension code runs inside the bot, with your user's permissions and without the approval hook. That is why `guard.py` refuses edits to `.agent/extensions/` from a chat session: if the agent could write there, it could give itself code that runs unchecked. You edit extensions yourself, from a terminal or an editor. Treat them like the bot's own code, and read anything you copy from somewhere else before you drop it in.
