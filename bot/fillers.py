#!/usr/bin/env python3
# Filler jobs: work that uses the part of the 5 hour window that would otherwise be lost. Standard library only.
#
# Your plan resets every 5 hours. If the window is about to reset and the week is under its ideal line, the room
# left would be wasted, so the bot starts one job from your own list. The decision costs no tokens: it reads only
# usage.json and a few state files. The bot calls decide() from its main loop and runs the job as a background job.
#
# The list is VAULT/.agent/fillers.json, in priority order (see vault/.agent/fillers.example.json):
#   [{"id": "tidy-notes", "text": "Check the notes for old or wrong lines and fix them.", "every_hours": 168}]
# Without "every_hours" an item runs once. What already ran is kept in .agent/telegram/fillers_state.json.
import json, os, re
from datetime import datetime, timedelta

FMT = "%Y-%m-%d %H:%M"

# Ceilings are a percentage of the 5 hour window. The estimates say how much one filler can use.
DAY_CEILING = 70       # 7-24: always leave room for when you write
NIGHT_CEILING = 90     # 1-6: nobody is talking
WEEK_CEILING = 90      # the ideal line reaches this at the weekly reset
LAST_DAY_CEILING = 95  # in the last 24 hours before the weekly reset, while there is room
SESSION_ESTIMATE = 15  # points of the window one filler may use
WEEK_ESTIMATE = 2      # points of the week
RESET_SOON_MIN = 90    # the window resets within this many minutes: the room is about to be lost
FRESH_NIGHT_MIN = 240  # at night: a window that has just started (at least 4 hours to its reset)
QUIET_MIN = 30         # no message from you in the last N minutes
PAUSE_MIN = 30         # between one filler and the next
DATA_MAX_MIN = 35      # a reading older than this is unknown
AUTOMATIC = ("[background job]", "[scheduled task", "[note from the system", "[I had started",
             "[mail watch:", "[a thought of yours", "[homebrain was just updated")


def parse(s):
    return datetime.strptime(s, FMT)


def load_items(path):
    # Broken entries are skipped: the file is edited by hand and by the agent, and must never stop the bot
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    items = []
    for d in data if isinstance(data, list) else []:
        if isinstance(d, dict) and isinstance(d.get("id"), str) and re.fullmatch(r"[\w-]{1,40}", d["id"]) \
                and isinstance(d.get("text"), str) and d["text"].strip():
            hours = d.get("every_hours")
            items.append({"id": d["id"], "text": d["text"].strip(),
                          "every_hours": hours if isinstance(hours, (int, float)) and hours > 0 else None})
    return items


def state_file(state):
    return os.path.join(state, "fillers_state.json")


def load_state(state):
    try:
        with open(state_file(state)) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    data.setdefault("items", {})
    return data


def pick(items, done, now):
    # First item (the order is the priority) that never ran, or is due again
    for it in items:
        last = (done.get("items") or {}).get(it["id"])
        if not last:
            return it
        try:
            if it["every_hours"] and now - parse(last) >= timedelta(hours=it["every_hours"]):
                return it
        except ValueError:
            return it
    return None


def mark_started(state, item, now):
    data = load_state(state)
    data["items"][item["id"]] = data["last_start"] = now.strftime(FMT)
    os.makedirs(state, exist_ok=True)
    tmp = state_file(state) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, state_file(state))


def job_text(item):
    return (f"[filler-{item['id']}] (Spare capacity job: the plan limits have room, so this runs on its own. "
            "Keep it modest and stop when it is done. If there is nothing worth telling the person, reply with just "
            f"SILENCE.)\n{item['text']}")


def week_line(now, st):
    # How much of the week may be used by now: (percentage, in_last_24_hours)
    reset = parse(st["week_reset"])
    if reset - now <= timedelta(hours=24):
        return LAST_DAY_CEILING, True
    passed = (now - (reset - timedelta(days=7))) / timedelta(days=7)
    return max(0.0, min(1.0, passed)) * WEEK_CEILING, False


def decide(now, st, last_activity, busy, last_start, next_heavy, last_busy=0.0):
    """Returns (True/False, reason). `now` is a datetime, `st` is usage.json. `last_activity`, `last_start`,
    `next_heavy` and `last_busy` are timestamps in seconds (or None), `busy` says something else is running."""
    if not st or "t" not in st:
        return False, "limits unknown"
    if now.timestamp() - st["t"] > DATA_MAX_MIN * 60:
        return False, "limits not up to date"
    if st["t"] <= (last_busy or 0):
        return False, "waiting for limits read after the last activity"
    if busy:
        return False, "something else is running"
    if last_activity and now.timestamp() - last_activity < QUIET_MIN * 60:
        return False, "you wrote recently"
    if last_start and now.timestamp() - last_start < PAUSE_MIN * 60:
        return False, "a filler has just started"
    if next_heavy and 0 <= next_heavy - now.timestamp() < 45 * 60:
        return False, "a heavy task is coming"
    night = 1 <= now.hour < 6
    try:
        left = (parse(st["session_reset"]) - now).total_seconds() / 60
        line, last_day = week_line(now, st)
    except (KeyError, TypeError, ValueError):
        return False, "reset times unknown"
    if not (0 < left <= RESET_SOON_MIN or (night and left >= FRESH_NIGHT_MIN)):
        return False, "the window is not about to reset"
    ceiling = NIGHT_CEILING if night else DAY_CEILING
    if (st.get("session_pct") or 0) + SESSION_ESTIMATE > ceiling:
        return False, f"5 hour window above {ceiling}%"
    if (st.get("week_pct") or 0) + WEEK_ESTIMATE > line:
        return False, f"week above the line ({line:.0f}%)"
    return True, "last 24 hours of the week" if last_day else "room under the line"


def last_activity(state):
    # Time of the last real message from you: automatic runs (scheduled tasks, background jobs) do not count
    best = 0.0
    try:
        with open(os.path.join(state, "chat.jsonl"), "rb") as f:
            f.seek(0, 2)
            start = max(0, f.tell() - 60000)
            f.seek(start)
            lines = f.read().decode("utf-8", "ignore").splitlines()
            if start:
                lines = lines[1:]  # the first line may be cut
    except OSError:
        return best
    for line in lines:
        try:
            d = json.loads(line)
            if isinstance(d.get("user"), str) and not d["user"].startswith(AUTOMATIC):
                best = max(best, float(d.get("t", 0)))
        except (ValueError, TypeError, AttributeError):
            continue
    return best


def next_heavy(tasks, now):
    # Scheduled tasks marked "heavy": true. Timestamp of the next one, or None.
    times = []
    for t in tasks if isinstance(tasks, list) else []:
        try:
            if isinstance(t, dict) and t.get("heavy") and t["at"] >= now.strftime(FMT):
                times.append(parse(t["at"]).timestamp())
        except (KeyError, TypeError, ValueError):
            continue
    return min(times, default=None)
