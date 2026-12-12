#!/usr/bin/python3 -I
"""Sends one short line to the person's own Telegram chat while a long job (a website, a form) is under way.

    python3 bot/say.py "Opening the airline site for the check-in, it takes a few minutes."

The job runs it at real milestones ("I'm on the airline site", "Anna done: seat 23C. Now Marco."), so the
person reads how it is going before the final reply. It talks
only to the chat of the bot that started claude (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, set by the bot for its
child processes), sends plain text only, at most MAX_CHARS characters and MAX_PER_REPLY messages for each reply
(AGENT_TURN, one per claude run, counted in AGENT_STATE_DIR/say_count.json). The guard lets this exact command through
without asking (hooks/guard.py). Standard library only.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

MAX_CHARS = 300
MAX_PER_REPLY = 4
WINDOW = 3600  # without AGENT_TURN, the count starts again after an hour


def take_slot(state, turn, now=None):
    """True when one more message fits in this reply, and count it."""
    now = now or time.time()
    path = os.path.join(state, "say_count.json")
    try:
        with open(path) as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    same = data.get("turn") == turn if turn else now - float(data.get("t") or 0) < WINDOW
    count = int(data.get("n") or 0) if same and isinstance(data.get("n"), int) else 0
    if count >= MAX_PER_REPLY:
        return False
    os.makedirs(state, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"turn": turn, "n": count + 1, "t": data.get("t") if same and data.get("t") else now}, f)
    os.replace(tmp, path)
    return True


def clean(text, token):
    text = " ".join(text.split())
    if token:
        text = text.replace(token, "[token]")
    return text[:MAX_CHARS - 1].rstrip() + "…" if len(text) > MAX_CHARS else text


def send(token, chat, text):
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=15) as r:
        return bool(json.load(r).get("ok"))


def main(argv, env):
    token, chat, state = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID"), env.get("AGENT_STATE_DIR")
    if len(argv) != 1 or not argv[0].strip():
        print('usage: say.py "one short sentence"', file=sys.stderr)
        return 2
    if not (token and chat and chat != "0" and state):
        print("say.py: not started by the bot, nothing sent", file=sys.stderr)
        return 1
    text = clean(argv[0], token)
    if not take_slot(state, env.get("AGENT_TURN", "")):
        print(f"say.py: already {MAX_PER_REPLY} messages in this reply, nothing sent: go on with the work")
        return 0
    try:
        ok = send(token, chat, text)
    except (OSError, ValueError) as e:  # never print the error itself: its text may carry the URL with the token
        print(f"say.py: not sent ({type(e).__name__}), go on with the work")
        return 0
    print("sent" if ok else "say.py: Telegram refused it, go on with the work")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
