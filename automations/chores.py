#!/usr/bin/env python3
"""Small chores that need no model and no tokens. Standard library only.

  chores.py autosave   commit the vault (and push if it has a remote). Stops if it finds an IBAN, a tax code or a key.
  chores.py backup     copy the vault to BACKUP_DIR (a folder, for example one in a synced cloud folder)
  chores.py heartbeat  tell you on Telegram which of today's deadlines are still open. Silent when there are none.
  chores.py lint       report broken links, orphan notes and stale pages. Writes .agent/lint.md in the vault.

Settings come from .env (VAULT_DIR, BACKUP_DIR, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID). Each run adds one line to
.agent/chores.log in the vault. The background service starts them (automations/service.py, python3 install.py).
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# What must never be committed in clear text: an IBAN, an Italian tax code, a long API key
SECRETS = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{4}\d{7}[A-Z0-9]{0,16}\b"
                     r"|\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b"
                     r"|\bsk-[A-Za-z0-9_-]{20,}")
LOCAL_NAME = re.compile(r"\.local\.[A-Za-z0-9]+$")
# Direct debits are taken by the bank: no need to remind you
AUTOMATIC = re.compile(r"direct debit|auto.?pay|standing order|addebit|domicili|\bSDD\b|\bRID\b", re.I)
SENT_MARK = ("[note from the system: you already sent this message on your own, the user wrote nothing here. "
             "Do not repeat it or greet again]")
SCOPE = ("01_wiki", "02_ops", "03_assets")
_spec = importlib.util.spec_from_file_location("agent_portable_for_chores", os.path.join(ROOT, "bot", "portable.py"))
portable = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(portable)
SKIP = ("05_archive", ".git", ".agent", "node_modules")
STALE_DAYS = 90


def load_env():
    env = {}
    try:
        for line in open(os.path.join(os.environ.get("AGENT_ENV_DIR") or ROOT, ".env")):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip().strip("\"'")
    except OSError:
        pass
    env.update({k: v for k, v in os.environ.items() if k in env})
    return env


def log(vault, text, now=None):
    path = os.path.join(vault, ".agent", "chores.log")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(f"{datetime.fromtimestamp(now or time.time()):%Y-%m-%d %H:%M} | {text}\n")


def notify(env, text):
    """Send a Telegram message. Returns True when Telegram accepted it."""
    token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=20) as r:
            return bool(json.load(r).get("ok"))
    except (OSError, ValueError):
        return False


def remember(vault, text, now=None):
    """The message goes into the chat history too. Otherwise the assistant does not know what it already wrote on its
    own: it says good morning twice, or repeats a reminder (seen 2026-12-22). The marker makes the next message start
    from a fresh session, which reads the history (bot/handoff.py)."""
    state = os.path.join(vault, ".agent", "telegram")
    if not os.path.isdir(state):
        return
    now = now or datetime.now().timestamp()
    with open(os.path.join(state, "chat.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": now, "ts": f"{datetime.fromtimestamp(now):%Y-%m-%d %H:%M}", "user": SENT_MARK,
                            "claude": text}) + "\n")
    open(os.path.join(state, "handoff_pending"), "w").close()


def tell(vault, env, text):
    """notify(), and the assistant remembers it said so."""
    sent = notify(env, text)
    if sent:
        remember(vault, text)
    return sent


def git_program():
    """git from PATH, or on Windows the one of Git Bash (bot/portable.py); "" when git is not installed."""
    return portable.find_git(os.environ.get("CLAUDE_CODE_GIT_BASH_PATH", ""))


def git(vault, *args):
    """Runs git in the vault. Without git it answers like a failed command (code 127), it never raises."""
    program = git_program()
    if not program:
        return subprocess.CompletedProcess(["git", *args], 127, "", "git is not installed")
    return subprocess.run([program, *args], cwd=vault, capture_output=True, text=True)


# ---------- autosave ----------

def find_secrets(vault, names):
    """Files among `names` (relative paths) that contain a secret in clear text. *.local.* files are exempt."""
    hits = []
    for name in names:
        if LOCAL_NAME.search(name):
            continue
        try:
            with open(os.path.join(vault, name), "rb") as f:
                text = f.read(2_000_000)
            if b"\0" in text:
                continue
            if SECRETS.search(text.decode("utf-8", "ignore")):
                hits.append(name)
        except OSError:
            continue
    return hits


LOCAL_ONLY = (".agent/chores.log", ".agent/lint.md", ".agent/photos.txt", ".agent/telegram/")


def keep_local(vault):
    """Ask git (in .git/info/exclude, which is never committed) to ignore the agent's own logs and chat state."""
    path = os.path.join(vault, ".git", "info", "exclude")
    try:
        have = open(path).read().split("\n") if os.path.exists(path) else []
        missing = [p for p in LOCAL_ONLY if p not in have]
        if missing:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a") as f:
                f.write("\n".join(missing) + "\n")
    except OSError:
        pass


def autosave(vault, env, today=None):
    today = today or date.today().isoformat()
    if not git_program():
        log(vault, "autosave: git is not installed, skipped (the backup works without it)")
        return 0
    if git(vault, "rev-parse", "--is-inside-work-tree").returncode != 0:
        log(vault, "autosave: the vault is not a git repository (run `git init` in it)")
        return 1
    keep_local(vault)
    git(vault, "add", "-A")
    if git(vault, "diff", "--cached", "--quiet").returncode == 0:
        log(vault, "autosave: nothing to commit")
        return 0
    names = [n for n in git(vault, "diff", "--cached", "--name-only", "--diff-filter=ACMR").stdout.split("\n") if n]
    leaks = find_secrets(vault, names)
    if leaks:
        git(vault, "reset", "-q")
        log(vault, "autosave: BLOCKED, secrets in clear text in " + ", ".join(leaks))
        tell(vault, env, f"Autosave stopped on {today}: sensitive data in clear text in {', '.join(leaks[:5])}. "
                         "Move it to a *.local.md file (git ignores those).")
        return 1
    commit = git(vault, "commit", "-q", "-m", f"chore: autosave {today} ({len(names)} files)")
    if commit.returncode != 0:
        log(vault, "autosave: commit failed: " + (commit.stderr.strip() or commit.stdout.strip())[-200:])
        tell(vault, env, f"Autosave failed on {today}: the commit did not go through. See .agent/chores.log.")
        return 1
    if git(vault, "remote").stdout.strip():
        push = git(vault, "push", "-q")
        if push.returncode != 0:
            log(vault, "autosave: committed, push failed: " + push.stderr.strip()[-200:])
            tell(vault, env, f"Autosave on {today}: committed, but the push failed. See .agent/chores.log.")
            return 1
        log(vault, f"autosave: ok, {len(names)} files, pushed")
    else:
        log(vault, f"autosave: ok, {len(names)} files (no remote, kept local)")
    return 0


# ---------- backup ----------

def backup(vault, env, keep=7):
    target = os.path.expanduser(env.get("BACKUP_DIR", ""))
    if not target:
        log(vault, "backup: BACKUP_DIR is not set, skipped")
        return 0
    vault_real, target_real = os.path.realpath(vault), os.path.realpath(target)
    if target_real == vault_real or target_real.startswith(vault_real + os.sep):
        log(vault, "backup: BACKUP_DIR must be outside the vault, skipped")
        return 1
    stamp = datetime.now().strftime("%Y-%m-%d")
    dest = os.path.join(target, f"vault-{stamp}")
    try:
        os.makedirs(target, exist_ok=True)
        if os.path.exists(dest):
            shutil.rmtree(dest)
        shutil.copytree(vault, dest, ignore=shutil.ignore_patterns(".git", "telegram", "__pycache__"))
        for old in sorted(d for d in os.listdir(target) if re.fullmatch(r"vault-\d{4}-\d{2}-\d{2}", d))[:-keep]:
            shutil.rmtree(os.path.join(target, old), ignore_errors=True)
    except OSError as e:
        log(vault, f"backup: failed: {e}")
        tell(vault, env, f"Backup failed on {stamp}: {e}")
        return 1
    log(vault, f"backup: ok, copy in {dest} (last {keep} kept)")
    return 0


# ---------- heartbeat ----------

def clean(line):
    t = re.sub(r"^- \[ \]\s*", "", line.strip())
    t = re.sub(r"(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s*(\([^)]*\))?\s*", "", t)  # today's date: you know already
    t = re.sub(r"[*`]", "", t).strip(" :;,-")
    if len(t) > 90:
        t = re.sub(r"\s+(and|with|of|to|for|the|a)$", "", t[:90].rsplit(" ", 1)[0].rstrip(" ,;:-")) + "..."
    return t


def due_today(path, today):
    """Open items of the deadlines note dated today. Direct debits are left out."""
    keys = (today.isoformat(), today.strftime("%d/%m/%Y"))
    out = []
    try:
        for line in open(path):
            if line.startswith("- [ ]") and any(k in line for k in keys) and not AUTOMATIC.search(line):
                out.append(clean(line))
    except OSError:
        pass
    return out


def heartbeat(vault, env, today=None):
    today = today or date.today()
    path = os.path.join(vault, env.get("DEADLINES_FILE") or "02_ops/finance/deadlines.md")
    items = due_today(path, today)
    if not items:
        log(vault, "heartbeat: nothing open today, no message")
        return 0
    these = "these things" if len(items) > 1 else "this one"
    text = (f"Hi, how did the day go? For today we had {these}:\n" + "\n".join("- " + i for i in items[:3])
            + "\nIf it is done tell me and I will tick it, otherwise we move it to when it suits you.")
    sent = tell(vault, env, text)
    log(vault, f"heartbeat: {len(items)} open, " + ("message sent" if sent else "message NOT sent"))
    return 0 if sent else 1


# ---------- lint ----------

PATH_RE = re.compile(r"`((?:0[0-5]_|\.agent/)[^`\s*<>]+\.(?:md|py|sh|csv|json))`")
LINK_RE = re.compile(r"\]\(((?!https?:|mailto:|file:|/|#)[^)\s]+\.md)(?:#[^)]*)?\)")


def md_files(vault):
    out = []
    for top in SCOPE:
        for dirpath, dirs, names in os.walk(os.path.join(vault, top)):
            dirs[:] = [d for d in dirs if d not in SKIP]
            out += [os.path.join(dirpath, n) for n in names if n.endswith(".md") and not LOCAL_NAME.search(n)]
    return sorted(out)


def days_since_commit(vault, rel):
    t = git(vault, "log", "-1", "--format=%ct", "--", rel).stdout.strip()
    return int((time.time() - int(t)) / 86400) if t else None


def lint(vault, env, out_path=None):
    files = md_files(vault)
    corpus = {}
    for p in files + [os.path.join(vault, "CLAUDE.md")]:
        try:
            corpus[p] = open(p, errors="ignore").read()
        except OSError:
            pass
    broken = []
    for p, text in corpus.items():
        rel = os.path.relpath(p, vault)
        for g in PATH_RE.findall(text):
            if not os.path.exists(os.path.join(vault, g)) and not os.path.exists(os.path.join(os.path.dirname(p), g)):
                broken.append(f"{rel}: `{g}`")
        for g in LINK_RE.findall(text):
            if not os.path.exists(os.path.normpath(os.path.join(os.path.dirname(p), g))) \
                    and not os.path.exists(os.path.join(vault, g)):
                broken.append(f"{rel}: ({g})")
    orphans = []
    for p in files:
        rel = os.path.relpath(p, vault)
        others = "\n".join(t for q, t in corpus.items() if q != p)
        stem, folder = os.path.splitext(os.path.basename(p))[0], os.path.dirname(rel)
        # A note counts as reachable when another file names it, or names its whole folder in backticks
        if not any(k in others for k in (os.path.basename(p), stem, rel, f"`{folder}`", f"`{folder}/`")) \
                and os.path.basename(p) != "README.md":
            orphans.append(rel)
    stale = []
    table = corpus.get(os.path.join(vault, "CLAUDE.md"), "").split("##", 1)[-1]
    for rel in sorted(set(re.findall(r"`(0[0-5]_[^`]+\.md)`", table))):
        days = days_since_commit(vault, rel) if os.path.exists(os.path.join(vault, rel)) else None
        if days is not None and days > STALE_DAYS:
            stale.append(f"{rel} ({days} days)")
    lines = [f"# Vault lint, {date.today().isoformat()}", "",
             f"Files checked: {len(files)}. Broken links: {len(broken)}. Orphans: {len(orphans)}. "
             f"Untouched for over {STALE_DAYS} days: {len(stale)}.", ""]
    for title, items in (("Broken links and paths", broken), ("Orphan notes (nothing mentions them)", orphans),
                         (f"Pages listed in CLAUDE.md untouched for over {STALE_DAYS} days", stale)):
        lines.append(f"## {title}")
        lines += [f"- {i}" for i in items[:30]] or ["- none"]
        if len(items) > 30:
            lines.append(f"- and {len(items) - 30} more")
        lines.append("")
    report = "\n".join(lines)
    out_path = out_path or os.path.join(vault, ".agent", "lint.md")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        f.write(report)
    log(vault, f"lint: {len(broken)} broken, {len(orphans)} orphans, {len(stale)} stale")
    return 0


COMMANDS = {"autosave": autosave, "backup": backup, "heartbeat": heartbeat, "lint": lint}


def main(argv):
    if len(argv) != 1 or argv[0] not in COMMANDS:
        print(__doc__, file=sys.stderr)
        return 2
    env = load_env()
    if env.get("CLAUDE_CODE_GIT_BASH_PATH"):  # where git lives on Windows when it is not on PATH
        os.environ.setdefault("CLAUDE_CODE_GIT_BASH_PATH", env["CLAUDE_CODE_GIT_BASH_PATH"])
    vault = os.path.expanduser(env.get("VAULT_DIR", ""))
    if not vault or not os.path.isdir(vault):
        print("VAULT_DIR is not set or does not exist (see .env)", file=sys.stderr)
        return 1
    return COMMANDS[argv[0]](vault, env)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
