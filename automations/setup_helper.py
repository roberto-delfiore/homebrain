#!/usr/bin/env python3
"""Telegram and schedule helpers for install.py. Standard library only.

The bot token is read from the TELEGRAM_BOT_TOKEN environment variable, never from the command line, so it does not
show up in `ps` output or in shell history.

    setup_helper.py check-token              print the bot username, exit 1 if the token is wrong
    setup_helper.py find-chat [seconds]      wait for a private message containing SETUP_CODE (an environment
                                             variable) and print the sender's chat id
    setup_helper.py send-test                send a short test message to TELEGRAM_CHAT_ID
    setup_helper.py schedule VAULT           write VAULT/.agent/telegram/scheduled.json from the example, if missing
    setup_helper.py plist TEMPLATE OUT key=value ...   fill a launchd template, escaping values for XML
"""
import importlib.util
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLE = os.path.join(HERE, "scheduled.example.json")


def api(method, http_timeout=30, **params):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set")
    data = urllib.parse.urlencode(params).encode()
    url = f"https://api.telegram.org/bot{token}/{method}"
    with urllib.request.urlopen(url, data, timeout=http_timeout) as r:
        reply = json.load(r)
    if not reply.get("ok"):
        raise SystemExit(f"Telegram said no: {reply.get('description', 'unknown error')}")
    return reply["result"]


def bot_username():
    try:
        me = api("getMe")
    except urllib.error.HTTPError as e:
        raise SystemExit("The token was rejected (HTTP %d). Copy it again from @BotFather." % e.code)
    except urllib.error.URLError as e:
        raise SystemExit(f"Could not reach Telegram: {e.reason}")
    return me.get("username", "")


def find_chat(seconds=180, code=""):
    # Skip anything that arrived before we started, then wait for the next private message that contains the
    # one-time code. Without the code, anyone who found the bot's name could write first and become the owner.
    old = api("getUpdates", offset=-1, timeout=0)
    offset = old[-1]["update_id"] + 1 if old else 0
    deadline = time.time() + seconds
    while time.time() < deadline:
        wait = max(1, min(25, int(deadline - time.time())))
        for up in api("getUpdates", http_timeout=wait + 10, offset=offset, timeout=wait):
            offset = up["update_id"] + 1
            msg = up.get("message") or {}
            if msg.get("chat", {}).get("type") == "private" and code in (msg.get("text") or ""):
                api("getUpdates", offset=offset, timeout=0)  # mark it as read so the bot does not answer it
                return msg["chat"]["id"]
    raise SystemExit("No message arrived. Run the installer again and write to the bot while it waits.")


def send_test():
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not chat:
        raise SystemExit("TELEGRAM_CHAT_ID is not set")
    texts = {"it": "Installazione finita. Questo è un messaggio di prova del tuo assistente: scrivimi qualcosa per provarlo.",
             "en": "Setup finished. This is a test message from your agent: write me something to try it."}
    api("sendMessage", chat_id=chat, text=texts.get(os.environ.get("LANGUAGE", "en")[:2], texts["en"]))


def next_slot(hhmm, repeat, now=None):
    # First date at or after now + 1 minute that matches the time (and a weekday, for "weekdays")
    now = now or datetime.now()
    h, m = map(int, hhmm.split(":"))
    at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if at <= now:
        at += timedelta(days=1)
    while repeat == "weekdays" and at.weekday() >= 5:
        at += timedelta(days=1)
    return at


def next_weekday(day, hhmm, now=None):
    now = now or datetime.now()
    at = next_slot(hhmm, "day", now)
    while at.weekday() != day:
        at += timedelta(days=1)
    return at


def build_schedule(example, now=None):
    # The example uses "time" (and "weekday" for weekly tasks) so it never contains a date in the past:
    # the bot runs any task whose date has passed as soon as it starts.
    # An entry with "enabled": false is an example the person can switch on later; it is not written.
    out = []
    for task in example:
        if task.get("enabled") is False:
            continue
        if "weekday" in task:
            at = next_weekday(int(task["weekday"]), task["time"], now)
        else:
            at = next_slot(task["time"], task.get("repeat", ""), now)
        out.append({"at": f"{at:%Y-%m-%d %H:%M}", "repeat": task.get("repeat", ""), "text": task["text"]})
    return [{k: v for k, v in t.items() if v} for t in out]


ENGLISH = {"kept": "kept your existing {path}", "wrote": "wrote {count} scheduled tasks to {path}"}


def schedule(vault, example=None, say=None):
    """Writes scheduled.json from `example` (install.py passes the routines the person chose) or from the example
    file. An existing file is kept. `say(key, **values)` tells what happened (install.py: in the chosen language)."""
    say = say or (lambda key, **values: print(ENGLISH[key].format(**values)))
    path = os.path.join(vault, ".agent", "telegram", "scheduled.json")
    if os.path.exists(path):
        say("kept", path=path)
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if example is None:
        with open(EXAMPLE) as f:
            example = json.load(f)
    tasks = build_schedule(example)
    with open(path, "w") as f:
        json.dump(tasks, f, indent=1)
    say("wrote", count=len(tasks), path=path)


def fill_plist(template, out, pairs):
    # Loaded by path: `python3 -I` does not put this folder on sys.path
    spec = importlib.util.spec_from_file_location("agent_service", os.path.join(HERE, "service.py"))
    service = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(service)
    service.fill_template(template, out, dict(pair.partition("=")[::2] for pair in pairs))


def main(argv):
    if not argv:
        raise SystemExit(__doc__)
    cmd, args = argv[0], argv[1:]
    if cmd == "check-token":
        print(bot_username())
    elif cmd == "find-chat":
        code = os.environ.get("SETUP_CODE", "")
        if not code:
            raise SystemExit("SETUP_CODE is not set")
        print(find_chat(int(args[0]) if args else 180, code))
    elif cmd == "send-test":
        send_test()
    elif cmd == "schedule" and len(args) == 1:
        schedule(args[0])
    elif cmd == "plist" and len(args) >= 2:
        fill_plist(args[0], args[1], args[2:])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
