#!/usr/bin/env python3
"""Weekly self-review: the agent looks back at its own week and gets a little better. Standard library only.

A LaunchAgent starts it on Monday at 07:30 (automations/launchd/review.plist.template). It gives one headless
`claude -p` session, under the guard, the last 7 days of chat, the messages the automations sent and the error
log, with the instructions in .agent/prompts/review.md. That session reads .agent/friction.md (written each night),
may make up to 3 small edits to .agent/prompts/*.md and up to 2 tone touches to soul.md, writes lessons to
.agent/lessons.md, adds at least one idea to .agent/ideas.md and writes a short summary to .agent/review_last.md.
The summary is then sent to you on Telegram. Ideas wait for your "yes #N" or "no #N" in the chat: nothing here
builds them. The agent cannot edit any code, the guard denies it.

Skipped when REVIEW=off or the plan limits are critical. For the owner only.
"""
import importlib.util, json, os, subprocess, sys, time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEEK = 7 * 86400
MAX_ERRORS = 8000
MAX_SUMMARY = 1200


def load_module(rel, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


night = load_module("automations/night.py", "agent_night_for_review")


def recent_log_lines(path, since):
    # Lines that start with "YYYY-MM-DD HH:MM", the format of every log of the bot, newer than `since`
    out = []
    try:
        for line in open(path, errors="replace"):
            try:
                t = time.mktime(datetime.strptime(line[:16], "%Y-%m-%d %H:%M").timetuple())
            except ValueError:
                continue
            if t > since:
                out.append(line.rstrip())
    except OSError:
        pass
    return "\n".join(out)[-MAX_ERRORS:]


def build_prompt(template, today, chat, sent, errors):
    return (f"{template}\n\nToday is {today}.\n\nThe chat of the last 7 days:\n{chat or '(none)'}\n\n"
            f"Messages sent by automations:\n{sent or '(none)'}\n\nErrors logged by the bot:\n{errors or '(none)'}")


def send_message(env, text):
    return load_module("automations/chores.py", "agent_chores_for_review").notify(env, text)


def run(vault, claude_bin, model, env, now=None):
    now = now or time.time()
    when = datetime.fromtimestamp(now)
    state = os.path.join(vault, ".agent", "telegram")
    os.makedirs(state, exist_ok=True)

    def note(text):
        with open(os.path.join(state, "review.log"), "a") as f:
            f.write(f"{when:%Y-%m-%d %H:%M} | {text}\n")

    if env.get("REVIEW", "on").lower() == "off":
        return 0
    usage = night.load_lib("usage")
    if usage.current(state, now).get("level") == "critical":
        note("limits are critical, the self-review waits for next week")
        return 0
    template = night.load_memory().read(os.path.join(vault, ".agent", "prompts", "review.md"))
    if not template:
        note("missing .agent/prompts/review.md")
        return 1
    since = now - WEEK
    prompt = build_prompt(template, f"{when:%Y-%m-%d (%A)}", night.exchanges(os.path.join(state, "chat.jsonl"), since),
                          night.sent_by_automations(os.path.join(state, "sent.jsonl"), since),
                          recent_log_lines(os.path.join(state, "errors.log"), since))
    prompt += night.with_language((env or {}).get("LANGUAGE", ""))
    guard = night.load_lib("portable").hook_settings(os.path.join(ROOT, "hooks", "guard.py"), 60)
    cmd = [claude_bin, "-p", prompt, "--output-format", "json", "--allowedTools", *night.TOOLS, "--settings", guard]
    if model:
        cmd += ["--model", model]
    run_env = dict(os.environ)
    run_env["AGENT_STATE_DIR"] = state
    for k in [k for k in run_env if k.startswith("AGENT_PROFILE") or k in ("AGENT_VAULT_DIR", "AGENT_EXTRA_RULES")]:
        del run_env[k]
    if (env or {}).get("EXTRA_RULES"):  # the owner's own rules on top of the guard
        run_env["AGENT_EXTRA_RULES"] = os.path.expanduser(env["EXTRA_RULES"])
    summary_path = os.path.join(vault, ".agent", "review_last.md")
    before = os.path.getmtime(summary_path) if os.path.exists(summary_path) else 0
    try:
        p = subprocess.run(cmd, cwd=vault, env=run_env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=1800)
        out = json.loads(p.stdout)
    except (subprocess.TimeoutExpired, ValueError, OSError) as e:
        note(f"error: {e}")
        return 1
    try:
        usage.record(state, "review", model, out, "review")
    except (OSError, TypeError, AttributeError):
        pass
    if p.returncode != 0 or out.get("is_error"):  # an expired login is an answer too: never take it for the work done
        note(f"error: claude exit {p.returncode}: {(out.get('result') or p.stderr or '').strip()[-200:]}")
        return 1
    if not os.path.exists(summary_path) or os.path.getmtime(summary_path) <= before:
        note("done, but no new review_last.md: nothing sent")
        return 0
    summary = "\n".join(l for l in open(summary_path, errors="replace").read().strip().splitlines()[:6]
                        if l.strip())[:MAX_SUMMARY]
    if summary and send_message(env, summary):
        with open(os.path.join(state, "sent.jsonl"), "a") as f:
            f.write(json.dumps({"ts": f"{when:%Y-%m-%d %H:%M}", "text": summary}, ensure_ascii=False) + "\n")
        load_module("automations/chores.py", "agent_chores_for_review").remember(vault, summary, now)
        note("done, summary sent")
    else:
        note("done, summary not sent (Telegram not configured or not reachable)")
    return 0


def main():
    env = night.load_env()
    vault = os.path.expanduser(env.get("VAULT_DIR", ""))
    if not vault or not os.path.isdir(vault):
        print("VAULT_DIR is not set or does not exist (see .env)", file=sys.stderr)
        return 1
    return run(vault, env.get("CLAUDE_BIN") or "claude", env.get("REVIEW_MODEL") or "sonnet", env)


if __name__ == "__main__":
    sys.exit(main())
