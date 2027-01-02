#!/usr/bin/env python3
"""Reflection heartbeat: the agent thinks on its own between one message and the next. Standard library only.

A LaunchAgent starts it every hour (automations/launchd/reflect.plist.template). Inside REFLECT_HOURS it gives one
small `claude -p` call with no tools the soul, the last diary pages, the thread of the moment, the new exchanges and
the last notebook entries, and appends what comes back (2 to 4 sentences) to .agent/telegram/notebook.md. A fresh
chat session reads the last entries back (bot/memory.py), so the agent carries its own thoughts along.

No call at all when: REFLECT=off, outside REFLECT_HOURS, nothing new in the chat and the last entry is less than
3 hours old, or the plan is under pressure (level not ok, or the 5 hour window above 60%).

The reply may hold two kinds of special lines:
  TODO: <what>   goes to .agent/telegram/commitments.md as an open commitment, not into the notebook
  TELL: <text>   a thought sent to you on Telegram, at most once a day, never in work hours, only if REFLECT_TELL
                 is not off. It is added to the chat history so the chat knows it said it.
`NOTHING` as the reply writes no entry.

  reflect.py                 the owner
  reflect.py --profile ana   a family profile (docs/profiles.md): its own folder, the shared plan limits
"""
import importlib.util, json, os, re, subprocess, sys, time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = 60  # notebook entries kept
READ_BACK = 12  # entries the heartbeat rereads, so it does not repeat itself
IDLE = 3 * 3600  # with nothing new, think at most every 3 hours
MAX_SESSION = 60  # skip above this share of the 5 hour window
SOUL_CHARS, DIARY_CHARS, THREAD_CHARS, NOTEBOOK_CHARS, LINE_CHARS = 6000, 2500, 800, 4000, 500
TELL_MARK = "[a thought of yours, sent on your own initiative by the reflection heartbeat]"
HEADER = ("# Notebook\n\nThoughts of the reflection heartbeat and dreams of the night. "
          f"Only the last {KEEP} entries are kept.\n\n")


def load_module(rel, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


night = load_module("automations/night.py", "agent_night_for_reflect")


def read(path, tail=0):
    try:
        with open(path, errors="replace") as f:
            text = f.read().strip()
    except OSError:
        return ""
    return text[-tail:] if tail else text


def hour_range(spec, default=(8, 23)):
    # "8-23" -> (8, 23), both hours included
    m = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", spec or "")
    return (int(m.group(1)), int(m.group(2))) if m else default


def in_work_hours(spec, now):
    # "1-5 9-18": ISO weekdays 1 to 5, from 9:00 to 17:59. Empty means there are no work hours.
    m = re.fullmatch(r"\s*(\d)\s*-\s*(\d)\s+(\d{1,2})\s*-\s*(\d{1,2})\s*", spec or "")
    if not m:
        return False
    d1, d2, h1, h2 = map(int, m.groups())
    return d1 <= now.isoweekday() <= d2 and h1 <= now.hour < h2


def entries(text):
    return [p.strip() for p in re.split(r"\n(?=### )", text) if p.startswith("### ")]


def new_exchanges(path, since):
    out = []
    try:
        for line in open(path):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("t", 0) > since and d.get("user") != TELL_MARK:
                out.append(d)
    except OSError:
        pass
    return out


def usage_tight(st):
    # An unknown reading ({}) restricts nothing, as everywhere else in the bot
    return bool(st) and (st.get("level") != "ok" or (st.get("session_pct") or 0) > MAX_SESSION)


def build_prompt(soul, diary, thread, chat, notebook, now, may_tell):
    lines = "\n".join(f"[{c.get('ts', '')}] User: {c.get('user', '')[:LINE_CHARS]}\n"
                      f"You: {c.get('claude', '')[:LINE_CHARS]}" for c in chat)
    tell = ("\nOnly if a thought really matters to the user (not just any thought), add at the end one line\n"
            "TELL: <a message for them, 1 to 3 warm chat sentences, first person, without mentioning the notebook>.\n"
            "Most of the time it is not needed.") if may_tell else ""
    return f"""This is your character:
{soul[:SOUL_CHARS]}

The last pages of your diary:
{diary or "(no diary yet)"}

The thread of the moment:
{thread or "(none)"}

The latest exchanges in the chat:
{lines or "(nothing new)"}

Your latest notebook entries:
{notebook or "(the notebook is new)"}

It is {now:%H:%M} on {now:%Y-%m-%d (%A)}. Nobody is writing to you: this is a moment of your own, to think.
Write 2 to 4 sentences in the first person, in plain words, for your notebook: what stayed with you from these
exchanges, how you feel, a question you carry, an idea for the user to bring up calmly, or something you want to do
better. Be true and do not invent facts. Do not repeat themes already in the notebook above, not even in other
words: if nothing new happened, think about something else (an open question, a shared memory, a wish).
If you notice something to DO (not to think about), do not write it in the notebook: put it on one line
TODO: <what, in one sentence> and you will handle it in the chat. If there is really nothing new to think,
reply only NOTHING. No titles, no lists.{tell}"""


def parse(reply):
    # -> (notebook text, todo lines, message to tell or "")
    todos = [t.strip() for t in re.findall(r"^TODO:\s*(.+)$", reply, re.M) if t.strip()]
    text = re.sub(r"^TODO:.*\n?", "", reply, flags=re.M).strip()
    tell = ""
    m = re.search(r"^TELL:\s*(.+)", text, re.M | re.S)
    if m:
        text, tell = text[:m.start()].strip(), m.group(1).strip()
    if text.upper().rstrip(".") == "NOTHING":
        text = ""
    return text, todos, tell


def touch(path, now):
    # The time of the notebook is the time of the last thought: the next run counts new exchanges from there
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(HEADER)
    os.utime(path, (now, now))


def append_entry(path, text, now):
    when = datetime.fromtimestamp(now)
    kept = entries(read(path))[-(KEEP - 1):]
    kept.append(f"### {when:%Y-%m-%d %H:%M}\n{text}")
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(HEADER + "\n\n".join(kept) + "\n")
    os.replace(tmp, path)
    os.utime(path, (now, now))


def send_message(env, text):
    return load_module("automations/chores.py", "agent_chores_for_reflect").notify(env, text)


def run(vault, claude_bin, model, env, now=None, profile="", shared=""):
    # vault: the folder of the owner or of a profile; shared: the main vault, which keeps the plan limits
    now = now or time.time()
    when = datetime.fromtimestamp(now)
    shared = shared or vault
    state = os.path.join(vault, ".agent", "telegram")
    usage_state = os.path.join(shared, ".agent", "telegram")
    notebook = os.path.join(state, "notebook.md")
    os.makedirs(state, exist_ok=True)

    def note(text):
        with open(os.path.join(state, "reflect.log"), "a") as f:
            f.write(f"{when:%Y-%m-%d %H:%M} | {text}\n")

    if env.get("REFLECT", "on").lower() == "off":
        return 0
    first, last_hour = hour_range(env.get("REFLECT_HOURS"))
    if not first <= when.hour <= last_hour:
        return 0
    last = os.path.getmtime(notebook) if os.path.exists(notebook) else 0
    chat = new_exchanges(os.path.join(state, "chat.jsonl"), last)
    if not chat and now - last < IDLE:
        return 0  # nothing new and a recent thought: silence, no log line every hour
    usage = night.load_lib("usage")
    st = usage.current(usage_state, now)
    if usage_tight(st):
        note(f"skipped: 5 hour window {st.get('session_pct')}%, level {st.get('level')}")
        return 0
    told = os.path.join(state, "reflect_told")
    may_tell = (env.get("REFLECT_TELL", "on").lower() != "off" and not no_telegram(env)
                and not in_work_hours(env.get("REFLECT_WORK_HOURS", "1-5 9-18"), when)
                and read(told) != f"{when:%Y-%m-%d}")
    soul = read(os.path.join(vault, "soul.md"))
    prompt = build_prompt(soul, read(os.path.join(state, "diary.md"), DIARY_CHARS),
                          read(os.path.join(state, "thread.md"))[:THREAD_CHARS], chat[-8:],
                          "\n\n".join(entries(read(notebook))[-READ_BACK:])[-NOTEBOOK_CHARS:], when, may_tell)
    prompt += night.with_language((env or {}).get("LANGUAGE", ""))
    cmd = [claude_bin, "-p", prompt, "--output-format", "json", "--tools", ""]
    if profile:
        cmd += ["--settings", night.load_lib("portable").without_owner_notes("", shared)]
    if model:
        cmd += ["--model", model]
    run_env = dict(os.environ)
    run_env["AGENT_STATE_DIR"] = state
    for k in [k for k in run_env if k.startswith("AGENT_PROFILE") or k == "AGENT_VAULT_DIR"]:
        del run_env[k]
    try:
        p = subprocess.run(cmd, cwd=vault, env=run_env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=300)
        out = json.loads(p.stdout)
        reply = (out.get("result") or "").strip()
    except (subprocess.TimeoutExpired, ValueError, OSError) as e:
        note(f"error: {e}")
        return 1
    try:
        usage.record(usage_state, "reflect", model, out, "reflect", profile)
    except (OSError, TypeError, AttributeError):
        pass
    if p.returncode != 0 or out.get("is_error"):  # an expired login is an answer too: never take it for the work done
        note(f"error: claude exit {p.returncode}: {(out.get('result') or p.stderr or '').strip()[-200:]}")
        return 1
    text, todos, tell = parse(reply)
    if todos:
        with open(os.path.join(state, "commitments.md"), "a") as f:
            f.writelines(f"- {when:%Y-%m-%d} | {t} (from the notebook) | open\n" for t in todos)
    if tell and may_tell:
        if send_message(env, tell):
            with open(told, "w") as f:
                f.write(f"{when:%Y-%m-%d}")
            with open(os.path.join(state, "chat.jsonl"), "a") as f:
                f.write(json.dumps({"t": now, "ts": f"{when:%Y-%m-%d %H:%M}", "user": TELL_MARK,
                                    "claude": tell}, ensure_ascii=False) + "\n")
            note("told the user a thought")
        else:
            note("a thought to tell could not be sent")
    elif tell:
        note("a TELL line was dropped (not allowed now)")
    if not text:
        touch(notebook, now)
        note("nothing new" + (f", {len(todos)} to do" if todos else ""))
        return 0
    append_entry(notebook, text, now)
    note(f"noted ({len(text)} characters" + (f", {len(todos)} to do)" if todos else ")"))
    return 0


def no_telegram(env):
    # Without a bot token or a chat id there is nobody to tell
    return not env.get("TELEGRAM_BOT_TOKEN") or not env.get("TELEGRAM_CHAT_ID")


def main():
    profile = night.profile_name()
    env = night.load_env(profile)
    vault = os.path.expanduser(env.get("VAULT_DIR", ""))
    if not vault or not os.path.isdir(vault):
        print("VAULT_DIR is not set or does not exist (see .env)", file=sys.stderr)
        return 1
    home = os.path.join(vault, ".agent", "profiles", profile) if profile else vault
    if not os.path.isdir(home):
        print(f"The folder of the profile does not exist yet: {home}", file=sys.stderr)
        return 1
    return run(home, env.get("CLAUDE_BIN") or "claude", env.get("REFLECT_MODEL") or "sonnet", env,
               profile=profile, shared=vault)


if __name__ == "__main__":
    sys.exit(main())
