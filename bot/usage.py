#!/usr/bin/env python3
# Limits and usage for the agent. Standard library only.
#
# Your plan has two limits that matter: the 5 hour window and the weekly limit. Running out of the weekly one is
# the worst case, because everything stops until it resets. This module keeps an eye on both without spending a
# token and lets the bot spend less when the week is getting tight.
#
#   usage.json          the last reading of `claude -p /usage` (a local command: no tokens, no browser, no login)
#   usage_history.jsonl one line per reading
#   ledger.jsonl        one line per run: who started it, model, tokens, weight
#
# The bot reads the limits every 30 minutes. Chats never block: at most a simple message goes to Sonnet when the
# week is nearly used up. The agent can look things up with:
#   python3 bot/usage.py limits       read the limits now and print one line
#   python3 bot/usage.py report [N]   what the last N days (default 7) cost, by source and by model
# The state folder is VAULT_DIR/.agent/telegram, or ./.agent/telegram when VAULT_DIR is not set.
import importlib.util, json, os, re, subprocess, sys, tempfile, time
from collections import defaultdict
from datetime import datetime, timedelta

WEEK = 7 * 24 * 3600
STALE = 3 * 3600  # a reading older than this counts as unknown, so nothing is restricted on old data
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def _texts():
    # bot/texts.py, loaded by path (python3 -I does not put this folder on sys.path)
    spec = importlib.util.spec_from_file_location("agent_texts", os.path.join(os.path.dirname(os.path.abspath(__file__)), "texts.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_t = _texts().t  # the messages people read (report, limits, warning) in their language, English by default


def state_dir(vault):
    return os.path.join(vault, ".agent", "telegram")


def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


# ---- reading the limits ----

def parse_reset(s, now):
    # "Nov 6 at 9pm", "Nov 12 at 6:30am" or just "9pm" -> local datetime of the next such moment
    m = re.search(r"(?:([A-Z][a-z]{2}) (\d{1,2})(?:,? \d{4})?(?: at |, ))?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", s or "")
    if not m or (m.group(1) and m.group(1) not in MONTHS):
        return None
    mon, day, h, mi, ap = m.groups()
    try:
        d = now.replace(month=MONTHS[mon], day=int(day)) if mon else now
        d = d.replace(hour=int(h) % 12 + (12 if ap == "pm" else 0), minute=int(mi or 0), second=0, microsecond=0)
        if d < now - timedelta(hours=1):  # no year, or only a time: it is the next occurrence
            d = d.replace(year=d.year + 1) if mon else d + timedelta(days=1)
    except ValueError:
        return None
    return d


def level(session, week, week_reset, now):
    # Pace of the week: use so far divided by the part of the week that has passed, projected to the reset.
    # At the start of the week the projection is noise, so it only counts after 15% of the week.
    proj, elapsed = None, 0
    if week is not None and week_reset:
        elapsed = 1 - (week_reset - now).total_seconds() / WEEK
        if elapsed >= 0.15:
            proj = round(week / elapsed)
    if (week or 0) >= 90 or ((proj or 0) >= 110 and elapsed >= 0.3) or (session or 0) >= 90:
        lvl = "critical"
    elif (week or 0) >= 75 or (proj or 0) >= 100 or (session or 0) >= 70:
        lvl = "watch"
    else:
        lvl = "ok"
    return lvl, proj


def _usage_text(claude_bin):
    # Without CLAUDE_CODE_OAUTH_TOKEN: with the long-lived token /usage prints only the session cost, never the plan
    # limits (seen 2026-12-12, every reading failed for two days), so it runs on the claude login of this computer
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_OAUTH_TOKEN"}
    out = subprocess.run([claude_bin, "-p", "/usage", "--output-format", "json"], capture_output=True, text=True,
                         timeout=120, cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL, env=env)
    try:
        return json.loads(out.stdout).get("result", "")
    except ValueError:
        raise RuntimeError("claude gave no JSON for /usage: " + (out.stderr or out.stdout).strip()[-200:])


def _hiccup(text):
    # Output without the plan limits: only the cost, or the usage breakdown without the Current lines
    return text.lstrip().startswith("Estimated cost") or ("% used" not in text and "contributing to your usage" in text)


def read_limits(state, claude_bin="claude", now=None, tries=3, wait=10):
    # Runs `claude -p /usage`, writes usage.json and returns it. Raises if the output is not understood.
    # Now and then the plan limits do not come back and claude prints only the session cost ("Estimated cost: ...",
    # seen live on 2026-11-29), or only the "What's contributing" part without the Current lines (Windows,
    # 2026-12-06): a hiccup, not a new format, so it is asked again a couple of times.
    now = now or datetime.now()
    for attempt in range(tries):
        text = _usage_text(claude_bin)
        limits = []
        # "Current week (all models): 31% used · day 3 of 7 · resets Dec 17 at 6am": since 2026-12 claude may put
        # more parts between the percentage and the reset, so the reset is looked for anywhere on the line
        for name, pct, rest in re.findall(r"Current ([^:\n]+): (\d+)% used([^\n]*)", text):
            reset = re.search(r"resets ([^·\n]+)", rest)
            r = parse_reset(reset.group(1) if reset else "", now)
            limits.append({"name": name.strip(), "pct": int(pct), "reset": f"{r:%Y-%m-%d %H:%M}" if r else ""})
        if limits or not _hiccup(text):
            break
        if attempt < tries - 1:
            time.sleep(wait)
    if not limits:
        if _hiccup(text):
            raise RuntimeError(f"plan limits not available right now ({tries} tries, no Current lines from claude)")
        raise RuntimeError("format of /usage not recognised: " + text[:200].replace("\n", " | "))
    sess = next((l for l in limits if l["name"].lower().startswith("session")), None)
    week = next((l for l in limits if l["name"].lower().startswith("week")), None)
    wr = datetime.strptime(week["reset"], "%Y-%m-%d %H:%M") if week and week["reset"] else None
    lvl, proj = level(sess and sess["pct"], week and week["pct"], wr, now)
    st = {"read": f"{now:%Y-%m-%d %H:%M}", "t": time.time(),
          "session_pct": sess and sess["pct"], "session_reset": sess and sess["reset"],
          "week_pct": week and week["pct"], "week_reset": week and week["reset"],
          "projection_pct": proj, "level": lvl, "limits": limits}
    os.makedirs(state, exist_ok=True)
    # Owner and profiles share this folder and may read at the same moment:
    # a unique temp name keeps one writer from moving the other's file away
    fd, tmp = tempfile.mkstemp(prefix="usage.", suffix=".tmp", dir=state)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(state, "usage.json"))
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    with open(os.path.join(state, "usage_history.jsonl"), "a") as f:
        f.write(json.dumps({k: st[k] for k in ("read", "session_pct", "week_pct", "level")}) + "\n")
    return st


def load(state):
    # The last reading whatever its age, or {}
    st = _load(os.path.join(state, "usage.json"), {})
    return st if isinstance(st, dict) else {}


def current(state, now=None):
    # The last reading if it is recent enough to trust, else {} (unknown: no restriction)
    st = load(state)
    return st if st and (now or time.time()) - st.get("t", 0) < STALE else {}


def summary(st, lang="en"):
    if not st:
        return _t(lang, "usage_unknown")
    short = lambda s: s[8:10] + "/" + s[5:7] + " " + s[11:] if s else "?"
    p = st.get("projection_pct")
    return (_t(lang, "usage_limits", time=st["read"][11:], session=st["session_pct"],
               session_reset=short(st["session_reset"]), week=st["week_pct"], week_reset=short(st["week_reset"]))
            + (_t(lang, "usage_pace", pct=p) if p is not None else "") + _t(lang, "usage_level", level=st["level"]))


def week_near_end(st):
    # Over 90% used, or on pace to run out before the reset with more than half already gone
    return bool(st) and ((st.get("week_pct") or 0) >= 90 or (
        (st.get("week_pct") or 0) >= 50 and (st.get("projection_pct") or 0) > 100))


# ---- which model ----

# Quality comes before saving: a wrong answer on health, money or a contract costs more than the tokens.
# TOPICS and THINK make a message important: with CLAUDE_MODEL=auto (the default) it goes to Opus, everything else to
# Sonnet. ASK only protects a message from being taken as simple when the week is tight.
TOPICS = (r"health|doctor|medic|hospital|pharmac|symptom|money|euro|dollar|pay|bank|transfer|mortgage|"
          r"tax|invoice|salary|payroll|insur|contract|legal|lawyer|notary|visa|passport|claim|"
          r"\bcv\b|resume|interview|application|offer|\bforms?\b|\bbills?\b")
THINK = r"decid|advice|explain|analy|compare|\bplan(s|ning)?\b|urgent"
ASK = r"why|how come|help|problem|\?"
# The same words in the languages of bot/texts.py, added by set_language (LANGUAGE in .env)
LANGUAGE_WORDS = {
    "it": ("salut|medic|ospedal|farmac|esami|dottor|sintom|visita|ricett|soldi|pagament|pagar|bonific|banca|mutuo|"
           "tasse|730|isee|inps|f24|contribut|stipend|busta paga|fattur|bollett|assicura|curricul|colloqu|"
           "candidatur|contratt|modul|pratic|guida|domanda|cittadinanz|passaport|avvocat|notai|ricors|reclam|"
           "consens|firma|spid",
           "decid|consigl|spiega|ragiona|analizz|confront|pianific|urgent",
           "perché|aiut|problem"),
}
# A background job is a long text written by the chat, which marks with "!" the ones that matter. Any TOPICS or THINK
# word anywhere in it sent shopping and gift searches to Opus (seen 2026-12-21: "offer" matched "offerta", a sale).
# So for a job only these words count, whole or as the start of a word, and only in its opening, where the task is.
JOB_OPENING = 300
JOB_WORDS = (r"health|doctor|medical|hospital|symptom|tax|taxes|mortgage|bank transfer|invoice|payroll|pension|insurance|"
             r"contract|legal|lawyer|notary|visa|passport|cv|resume|job (?:application|interview|offer)")
JOB_LANGUAGE_WORDS = {
    "it": (r"salute|medic[oaih]\w*|ospedal\w*|farmac\w*|sintom\w*|bonific\w*|mutuo|tasse|730|isee|inps|f24|contribut\w*|"
           r"busta paga|fattur\w*|bollett\w*|assicura\w*|curriculum|colloqui\w*|candidatur\w*|contratt\w*|"
           r"pratica|pratiche|cittadinanz\w*|passaport\w*|avvocat\w*|notai\w*|ricors\w*|reclam[oi]|spid"),
}
SIMPLE_WORDS = {"it": "fatto|pagato|va bene|perfetto|grazie|ciao|buongiorno|buonanotte|buonasera|sì|si|segna|"
                      "ricordami|promemoria|ottimo|bene"}
IMPORTANT = re.compile(TOPICS + "|" + THINK, re.I)
SENSITIVE = re.compile(TOPICS + "|" + THINK + "|" + ASK, re.I)
JOB_IMPORTANT = re.compile(r"\b(?:" + JOB_WORDS + r")\b", re.I)
SIMPLE = re.compile(r"^(done|paid|ok|okay|fine|perfect|thanks|thank you|hi|hello|good morning|good night|good evening|"
                    r"yes|yep|no|note|noted|remind me|reminder|top|great|nice|cool)\b", re.I)


def set_language(lang):
    """The built-in words of the language chosen at setup, so the choice of model works without settings."""
    global JOB_IMPORTANT
    topics, think, ask = LANGUAGE_WORDS.get((lang or "").strip().lower(), ("", "", ""))
    job = JOB_LANGUAGE_WORDS.get((lang or "").strip().lower())
    if job:
        JOB_IMPORTANT = re.compile(JOB_IMPORTANT.pattern + r"|\b(?:" + job + r")\b", re.I)
    if topics:
        add_words(topics + "|" + think, SIMPLE_WORDS.get(lang.strip().lower(), ""))
        add_words(ask, important=False)


def add_words(sensitive="", simple="", important=True, jobs=False):
    """Words of your own language, from MODEL_SENSITIVE_WORDS and MODEL_SIMPLE_WORDS in .env (separated by |).
    Sensitive words also make a message important, so with CLAUDE_MODEL=auto it goes to Opus."""
    global SENSITIVE, SIMPLE, IMPORTANT, JOB_IMPORTANT
    words = lambda s: "|".join(re.escape(w.strip()) for w in s.split("|") if w.strip())
    if words(sensitive):
        SENSITIVE = re.compile(SENSITIVE.pattern + "|" + words(sensitive), re.I)
        if important:
            IMPORTANT = re.compile(IMPORTANT.pattern + "|" + words(sensitive), re.I)
        if jobs:
            JOB_IMPORTANT = re.compile(JOB_IMPORTANT.pattern + "|" + words(sensitive), re.I)
    if words(simple):
        SIMPLE = re.compile(SIMPLE.pattern[:-len(r")\b")] + "|" + words(simple) + r")\b", re.I)


def important_job(task):
    return bool(JOB_IMPORTANT.search(task[:JOB_OPENING]))


def simple_message(text):
    t = text.strip()
    return len(t) <= 120 and "\n" not in t and not t.startswith("[") and bool(SIMPLE.match(t)) \
        and not SENSITIVE.search(t)


def is_auto(base):
    return (base or "auto").strip().lower() == "auto"


def pick_model(text, st, base, background, background_model):
    # `base` is CLAUDE_MODEL: "auto" (or empty, the default) picks for each message, a model name fixes it.
    # Auto: important messages (money, health, documents, forms, a decision, an analysis) and important jobs (see
    # JOB_WORDS) go to Opus, even when the week is tight, because a mistake there costs more than the tokens;
    # everything else goes to Sonnet.
    if is_auto(base):
        if important_job(text) if background else (IMPORTANT.search(text) and not simple_message(text)):
            return "opus"
        return background_model if background and background_model not in ("", "same", "auto") else "sonnet"
    # A fixed model: background jobs go to `background_model` ("same" keeps `base`) unless they touch something
    # sensitive and the week still has room.
    if background:
        if background_model in ("", "same") or (SENSITIVE.search(text) and not week_near_end(st)):
            return base
        return background_model
    if week_near_end(st) and simple_message(text):
        return "sonnet"
    return base


def prompt_note(st, switched):
    # One paragraph for the prompt: the agent knows the limits and says so when it was moved to Sonnet
    if not st:
        return ""
    return ("\n\n" + summary(st)
            + (" You are running on Sonnet instead of the usual model to save the week: if it is the first time "
               "today, say so in half a sentence." if switched else ""))


# ---- the ledger ----

def context_size(d):
    # How big the session is: what the last request of the run read. `usage` adds up every step of the run, so a reply
    # with two tool calls counts the same context three times (seen 2026-12-21: sessions of ~50k tokens looked over
    # 120k and were closed, one new session in three, each writing its context into the cache again).
    u = d.get("usage") or {}
    steps = [s for s in u.get("iterations") or [] if isinstance(s, dict)]
    return sum((steps[-1] if steps else u).get(k) or 0
               for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def run_cost(total, before):
    # With --resume claude reports the cost of the whole session so far, not of this run (seen 2026-12-21: a run with
    # no tokens cost as much as the one before it). `before` is the total after the previous run. A smaller total
    # means a claude that counts each run alone.
    return total - before if before and total >= before else total


def record(state, who, model, d, key="", profile=""):
    # `d` is the JSON that `claude -p --output-format json` printed. The weight is the list price of the run:
    # cache reads weigh little, cache writes and Opus weigh a lot, so it follows the plan limits better than tokens.
    u = d.get("usage") or {}
    row = {"ts": f"{datetime.now():%Y-%m-%d %H:%M}", "who": who, "profile": profile, "key": key,
           "model": model or "default",
           "tokens": sum(u.get(k, 0) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                "cache_creation_input_tokens")),
           "output": u.get("output_tokens", 0), "cost": round(d.get("total_cost_usd") or 0, 4),
           "written": u.get("cache_creation_input_tokens", 0), "read": u.get("cache_read_input_tokens", 0)}
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, "ledger.jsonl"), "a") as f:
        f.write(json.dumps(row) + "\n")


def rows(state, days, now=None):
    since = f"{(now or datetime.now()) - timedelta(days=days):%Y-%m-%d %H:%M}"
    out = []
    try:
        with open(os.path.join(state, "ledger.jsonl")) as f:
            for line in f:
                try:
                    r = json.loads(line)
                    if r["ts"] >= since and isinstance(r["tokens"], int):
                        out.append(r)
                except (ValueError, KeyError, TypeError):
                    pass
    except OSError:
        pass
    return out


def report(state, days=7, now=None, profile=None, lang="en"):
    # profile=None is the owner's view of the whole subscription, a profile name shows only that profile's runs
    data = rows(state, days, now)
    if profile is not None:
        data = [r for r in data if r.get("profile", "") == profile]
    if not data:
        return _t(lang, "usage_none", days=days)
    share = lambda key: ", ".join(f"{k} {v * 100 // tot}%" for k, v in
                                  sorted(by[key].items(), key=lambda x: -x[1]))
    by = {"who": defaultdict(int), "model": defaultdict(int), "profile": defaultdict(int)}
    for r in data:
        by["who"][r["who"]] += r["tokens"]
        by["model"][r["model"]] += r["tokens"]
    tot = sum(by["who"].values()) or 1
    out = [_t(lang, "usage_total", days=days, millions=tot / 1e6, runs=len(data)),
           _t(lang, "usage_by_source", share=share("who")), _t(lang, "usage_by_model", share=share("model"))]
    if profile is None and any(r.get("profile") for r in data):
        for r in data:
            by["profile"][r.get("profile") or "owner"] += r["tokens"]
        out.append(_t(lang, "usage_by_person", share=share("profile")))
    heavy = sorted(data, key=lambda r: -r["tokens"])[:3]
    out.append(_t(lang, "usage_heaviest", runs="; ".join(f"{r['ts']} {r['who']} {r['model']} {r['tokens'] / 1e6:.1f}M"
                                                       for r in heavy)))
    cost = sum(r.get("cost", 0) for r in data)
    out.append(_t(lang, "usage_weight", cost=cost, each=cost / len(data)))
    st = current(state)
    return "\n".join(out + ([summary(st, lang)] if st else []))


def rising(state, now=None, recent=3, before=7, rise=1.4, lang="en"):
    # Daily check (zero tokens): has the weight per chat message, or per day, gone up by more than 40% in the last
    # 3 days compared with the 7 before? Returns a sentence only when it did.
    now = now or datetime.now()
    data = rows(state, recent + before, now)
    cut = f"{now - timedelta(days=recent):%Y-%m-%d %H:%M}"
    new, old = [r for r in data if r["ts"] >= cut], [r for r in data if r["ts"] < cut]
    if not old:
        return ""
    span = now - timedelta(days=recent) - datetime.strptime(min(r["ts"] for r in old), "%Y-%m-%d %H:%M")
    old_days = max(span.total_seconds() / 86400, 1)
    up = []
    a = [r["cost"] for r in new if r["who"] == "chat"]
    b = [r["cost"] for r in old if r["who"] == "chat"]
    if len(a) >= 5 and len(b) >= 5 and sum(b) and sum(a) / len(a) > rise * sum(b) / len(b):
        up.append(_t(lang, "usage_per_message", pct=(sum(a) / len(a)) / (sum(b) / len(b)) * 100 - 100))
    day_new, day_old = sum(r["cost"] for r in new) / recent, sum(r["cost"] for r in old) / old_days
    if day_old and day_new > rise * day_old:
        up.append(_t(lang, "usage_per_day", pct=day_new / day_old * 100 - 100))
    if not up:
        return ""
    return _t(lang, "usage_rising", what="; ".join(up), recent=recent, before=before)


def main(argv, env=os.environ):
    vault = os.path.expanduser(env.get("VAULT_DIR") or os.getcwd())
    state = state_dir(vault)
    cmd = argv[0] if argv else ""
    if cmd == "limits":
        print(summary(read_limits(state, env.get("CLAUDE_BIN") or "claude")))
    elif cmd == "report":
        days = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 7
        print(report(state, days))
    elif cmd == "check":
        print(rising(state))
    else:
        print("usage: usage.py limits | report [days] | check", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
