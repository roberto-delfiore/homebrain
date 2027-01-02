#!/usr/bin/env python3
# Nightly tidy-up of the agent's memory. A LaunchAgent starts it at 23:00 (automations/launchd/night.plist.template).
# It indexes the vault for search, then gives the exchanges since the last run to one headless `claude -p` session
# that files lasting facts into the right notes, writes the diary and updates the commitments list. On dream nights
# (DREAM_DAYS) it also writes a dream in the notebook, and on the last day of the month a month summary.
# No new exchanges means no model call and no tokens, except on those nights when there is a diary to draw from.
# Standard library only.
import importlib.util, json, os, re, subprocess, sys, time
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_CHAT = 80000
MAX_SENT = 15000
TOOLS = ["Read", "Edit", "Write", "Glob", "Grep"]


def read_env_file(path, env):
    try:
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip().strip("\"'")
    except OSError:
        pass


def load_env(profile=""):
    env = {}
    env_dir = os.environ.get("AGENT_ENV_DIR") or ROOT  # the test run points it at an empty folder
    read_env_file(os.path.join(env_dir, ".env"), env)
    if profile:
        read_env_file(os.path.join(env_dir, ".env." + profile), env)
    env.update({k: v for k, v in os.environ.items() if k in env})
    # the long-lived login from `claude setup-token`, and on Windows the Git Bash that Claude Code needs (see the bot)
    for key in ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH"):
        if env.get(key):
            os.environ[key] = env[key]
    return env


def profile_name(argv=None):
    # `night.py --profile ana` tidies the memory of a family profile (docs/profiles.md), no profile means the owner
    argv = sys.argv[1:] if argv is None else argv
    name = argv[argv.index("--profile") + 1] if "--profile" in argv[:-1] else os.environ.get("AGENT_PROFILE", "")
    if name and not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", name):
        raise SystemExit("The profile name is a lower case word of up to 24 letters, digits, - or _")
    return name


def load_lib(name):
    path = os.path.join(ROOT, "bot", name + ".py")
    spec = importlib.util.spec_from_file_location("agent_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_memory():
    return load_lib("memory")


def exchanges(path, since):
    # The chat since the last run, newest part kept when it is too long
    out = []
    try:
        for line in open(path):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("t", 0) > since:
                out.append(f"[{d.get('ts')}] User: {d.get('user', '')}\nAgent: {d.get('claude', '')}\n")
    except OSError:
        pass
    return "\n".join(out)[-MAX_CHAT:]


def sent_by_automations(path, since):
    out = []
    try:
        for line in open(path):
            try:
                d = json.loads(line)
                t = time.mktime(datetime.strptime(d["ts"], "%Y-%m-%d %H:%M").timetuple())
            except (ValueError, KeyError):
                continue
            if t > since:
                out.append(f"[{d['ts']}] {d.get('text', '')[:600]}")
    except OSError:
        pass
    return "\n".join(out)[-MAX_SENT:]


def night_flags(day, dream_days="3,6"):
    # Decided here, not by the model: it would have to guess the weekday and the length of the month.
    # dream_days are ISO weekdays (1 = Monday), "3,6" = Wednesday and Saturday, empty = no dreams.
    days = {int(d) for d in re.findall(r"\d", dream_days or "")}
    return {"dream": day.isoweekday() in days, "last_day": (day + timedelta(days=1)).day == 1,
            "sunday": day.isoweekday() == 7}


def build_prompt(template, today, chat, sent, flags=None):
    flags = flags or {}
    yes = lambda k: "yes" if flags.get(k) else "no"
    return (f"{template}\n\nToday is {today}. Sunday: {yes('sunday')}. Last day of the month: {yes('last_day')}. "
            f"Dream night: {yes('dream')}.\n\nExchanges since the last tidy-up:\n{chat or '(none today)'}\n\n"
            f"Messages sent by automations:\n{sent}")


def profile_note(home):
    # The template is written for the owner and names files without their folder: a profile looked for them in the
    # shared vault and lost its first turns on refusals, every night (seen 2026-12-22 to 2026-12-29)
    p = lambda *parts: os.path.join(home, *parts)
    rules = (f"The table of the notes is in {p('CLAUDE.md')}." if os.path.exists(p("CLAUDE.md")) else
             f"There is no CLAUDE.md for you: do not look for it, find the right note with Glob in {home}.")
    return ("\n\n## Your folder\n"
            f"You tidy up the notes of one person of the family. Everything is inside {home}: the vault around it belongs "
            f"to somebody else and is closed to you, so never open a path outside. {rules} The files named above are:\n"
            + "".join(f"- {p(*f)}\n" for f in ((".agent", "telegram", "diary.md"), (".agent", "telegram", "commitments.md"),
                                              (".agent", "telegram", "notebook.md"), (".agent", "friction.md"),
                                              (".agent", "memory.md"), ("soul.md",)))
            + "One of them may not exist yet. A deadline, or a fact whose note named above is outside this folder, goes in "
              "a note of this folder. Use Read, Glob, Grep, Edit and Write with full paths; there is no Bash here.")


def with_language(code):
    # The person's language (LANGUAGE in .env, a profile's own or else the owner's), as one line at the end
    line = load_lib("texts").language_line(code)
    return "\n\n" + line if line else ""


def run(vault, claude_bin, model, now=None, profile="", shared="", dream_days="3,6", extra_rules="", language=""):
    # vault: the folder to tidy. For a profile that is its own small vault inside the shared one (`shared`), which
    # keeps the plan limits and the ledger for everybody.
    now = now or time.time()
    shared = shared or vault
    usage_state = os.path.join(shared, ".agent", "telegram")
    state = os.path.join(vault, ".agent", "telegram")
    marker = os.path.join(state, "night_last")
    log = os.path.join(state, "night.log")
    os.makedirs(state, exist_ok=True)

    def note(text):
        with open(log, "a") as f:
            f.write(f"{datetime.fromtimestamp(now):%Y-%m-%d %H:%M} | {text}\n")

    memory = load_memory()
    added, total = memory.index(vault)
    try:
        since = float(open(marker).read())
    except (OSError, ValueError):
        since = now - 86400
    chat = exchanges(os.path.join(state, "chat.jsonl"), since)
    flags = night_flags(datetime.fromtimestamp(now), dream_days)
    # A dream or the monthly re-reading needs a diary to draw from, and is worth a run even on a quiet day
    special = (flags["dream"] or flags["last_day"]) and memory.read(os.path.join(state, "diary.md"))
    if not chat.strip() and not special:
        with open(marker, "w") as f:
            f.write(str(now))
        note(f"no new exchanges, indexed {added} pieces")
        return 0
    template = memory.read(os.path.join(vault, ".agent", "prompts", "night.md")) \
        or (memory.read(os.path.join(shared, ".agent", "prompts", "night.md")) if profile else "")
    if not template:
        note("missing .agent/prompts/night.md")
        return 1
    usage = load_lib("usage")
    if usage.current(usage_state, now).get("level") == "critical":
        # The week is nearly gone: the tidy-up can wait one more night, the marker stays and nothing is lost
        note("limits are critical, tidy-up postponed to the next night")
        return 0
    prompt = build_prompt(template + (profile_note(vault) if profile else ""),
                          f"{datetime.fromtimestamp(now):%Y-%m-%d (%A)}", chat,
                          sent_by_automations(os.path.join(state, "sent.jsonl"), since), flags)
    prompt += with_language(language)
    guard = load_lib("portable").hook_settings(os.path.join(ROOT, "hooks", "guard.py"), 60)
    if profile:
        guard = load_lib("portable").without_owner_notes(guard, shared)
    cmd = [claude_bin, "-p", prompt, "--output-format", "json", "--allowedTools", *TOOLS, "--settings", guard]
    if profile:
        cmd += ["--disallowedTools", "Bash"]
    if model:
        cmd += ["--model", model]
    env = dict(os.environ)
    env["AGENT_STATE_DIR"] = state
    for k in [k for k in env if k.startswith("AGENT_PROFILE") or k in ("AGENT_VAULT_DIR", "AGENT_EXTRA_RULES")]:
        del env[k]
    if extra_rules:  # the owner's own rules on top of the guard (EXTRA_RULES in .env)
        env["AGENT_EXTRA_RULES"] = os.path.expanduser(extra_rules)
    if profile:  # the tidy-up of a profile may only touch that profile's folder
        env.update({"AGENT_PROFILE_DIR": vault, "AGENT_VAULT_DIR": shared, "AGENT_PROFILE_VAULT": "none",
                    "AGENT_PROFILE_ACTIONS": "deny", "AGENT_PROFILE_MCP": "0"})
    try:
        p = subprocess.run(cmd, cwd=vault, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=1800)
        out = json.loads(p.stdout)
        result = (out.get("result") or "").replace("\n", " | ")
    except (subprocess.TimeoutExpired, ValueError, OSError) as e:
        note(f"error: {e}")
        return 1
    try:
        usage.record(usage_state, "night", model, out, "night", profile)
    except (OSError, TypeError, AttributeError):
        pass
    if p.returncode != 0 or out.get("is_error"):  # an expired login is an answer too: never take it for the work done
        note(f"error: claude exit {p.returncode}: {(out.get('result') or p.stderr or '').strip()[-200:]}")
        return 1
    with open(marker, "w") as f:
        f.write(str(now))
    note(result[:500] or "done")
    return 0


def main():
    profile = profile_name()
    env = load_env(profile)
    vault = os.path.expanduser(env.get("VAULT_DIR", ""))
    if not vault or not os.path.isdir(vault):
        print("VAULT_DIR is not set or does not exist (see .env)", file=sys.stderr)
        return 1
    home = os.path.join(vault, ".agent", "profiles", profile) if profile else vault
    if not os.path.isdir(home):
        print(f"The folder of the profile does not exist yet: {home}", file=sys.stderr)
        return 1
    # The Mac Photos index (docs/photos.md): the owner with PHOTOS=1, a profile only with PROFILE_PHOTOS=1
    if env.get("PROFILE_PHOTOS" if profile else "PHOTOS") == "1":
        try:
            os.makedirs(os.path.join(home, ".agent", "telegram"), exist_ok=True)
            with open(os.path.join(home, ".agent", "telegram", "night.log"), "a") as f:
                f.write(f"{datetime.now():%Y-%m-%d %H:%M} | {load_lib('photos').refresh(home)[1]}\n")
        except Exception as e:  # the tidy-up goes on whatever happens here
            print(f"photos index skipped: {e}", file=sys.stderr)
    return run(home, env.get("CLAUDE_BIN") or "claude", env.get("NIGHT_MODEL") or "sonnet", profile=profile,
               shared=vault, dream_days=env.get("DREAM_DAYS", "3,6"), extra_rules=env.get("EXTRA_RULES", ""),
               language=env.get("LANGUAGE", ""))


if __name__ == "__main__":
    sys.exit(main())
