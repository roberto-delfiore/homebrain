#!/usr/bin/env python3
# Long-term memory for the agent. Standard library only (SQLite FTS5 ships with macOS python).
#
# Five things live here:
#   diary        .agent/telegram/diary.md       written every night by automations/night.py
#   thread       .agent/telegram/thread.md      "the thread of the moment", written by the agent (THREAD: line)
#   commitments  .agent/telegram/commitments.md promises the agent made in chat, one line each
#   notebook     .agent/telegram/notebook.md    the agent's own thoughts (automations/reflect.py) and dreams
#   recall       .agent/telegram/recall.db      full text search over chat, diary and the vault notes
#
# The bot calls context() when it starts a fresh session, so a restart of the conversation loses nothing.
# The agent calls the command line to look things up:
#   python3 bot/memory.py search "words"     prefixes: "insur*"   phrases: '"car service"'
#   python3 bot/memory.py index              only what is new or changed (night.py runs it)
# The vault is VAULT_DIR, or the current folder when that is not set (the agent runs inside the vault).
import glob, json, os, re, sqlite3, sys
from datetime import date, datetime, timedelta

DIARY_CHARS = 6000
THREAD_CHARS = 1500
NOTEBOOK_CHARS = 1500
NOTEBOOK_ENTRIES = 3
MAX_COMMITMENTS = 15
COMMITMENT_DAYS = 14  # a promise overdue by more than this is not shown: old ones took the place of the new
SKIP_DIRS = {"05_archive", "node_modules"}


def state_dir(vault):
    return os.path.join(vault, ".agent", "telegram")


def read(path):
    try:
        with open(path, errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


# ---- what goes into a fresh session ----

def diary_text(path, today=None):
    # Month and week summaries plus the entries of the last 7 days. The newest summaries win when the diary is long.
    text = read(path)
    if not text:
        return ""
    limit = f"{(today or date.today()) - timedelta(days=7):%Y-%m-%d}"
    parts = re.split(r"\n(?=##+ )", text)
    months = [p for p in parts if re.match(r"### \d{4}-\d{2}\b(?!-)", p)]
    weeks = [p for p in parts if p.startswith("### Week")][-2:]
    days = [p for p in parts if re.match(r"### \d{4}-\d{2}-\d{2}", p) and p[4:14] >= limit]
    body = "\n".join(days)
    for p in reversed(weeks + months):
        if len(body) + len(p) > DIARY_CHARS:
            break
        body = p + "\n" + body
    return body.strip()[-DIARY_CHARS:]


def notebook_text(path):
    # The last few entries of the notebook, newest kept when they are long
    parts = [p.strip() for p in re.split(r"\n(?=### )", read(path)) if p.startswith("### ")]
    return "\n\n".join(parts[-NOTEBOOK_ENTRIES:])[-NOTEBOOK_CHARS:].strip()


def context(state, today=None):
    out = ""
    diary = diary_text(os.path.join(state, "diary.md"), today)
    if diary:
        out += "\n\nYour diary (written by you every night: months, weeks, the last days):\n" + diary
    thread = os.path.join(state, "thread.md")
    text = read(thread)
    if text:
        stamp = f"{datetime.fromtimestamp(os.path.getmtime(thread)):%Y-%m-%d %H:%M}"
        out += f"\n\nThe thread of the moment (you wrote it after your last reply, {stamp}):\n{text[:THREAD_CHARS]}"
    thoughts = notebook_text(os.path.join(state, "notebook.md"))
    if thoughts:
        out += ("\n\nYour own recent thoughts (you wrote them between messages, or dreamed them at night). Use them if "
                "it comes naturally, do not quote them as a file:\n" + thoughts)
    open_items = [l.strip() for l in read(os.path.join(state, "commitments.md")).splitlines()
                  if l.startswith("- ") and re.search(r"\| open( \(late\))?\s*$", l)]
    oldest = f"{(today or date.today()) - timedelta(days=COMMITMENT_DAYS):%Y-%m-%d}"
    open_items = [l for l in open_items if not re.match(r"- \d{4}-\d\d-\d\d", l) or l[2:12] >= oldest]
    if open_items:
        # By date, not by place in the file: with more than MAX_COMMITMENTS the nearest ones were hidden (seen 2026-12-31).
        # Without a date they come last.
        open_items.sort(key=lambda l: l[2:12] if re.match(r"- \d{4}-\d\d-\d\d", l) else "9999")
        more = len(open_items) - MAX_COMMITMENTS
        out += ("\n\nYour open commitments (promised in chat, keep them; if one is late, catch up naturally):\n"
                + "\n".join(open_items[:MAX_COMMITMENTS])
                + (f"\n({more} more, later or without a date, in .agent/telegram/commitments.md)" if more > 0 else ""))
    return out


def save_thread(state, value):
    # "topic | waiting for | mood": the agent rewrites the whole thread each time, so keep it short
    value = " | ".join(p.strip() for p in value.split("|") if p.strip())[:THREAD_CHARS]
    if not value:
        return
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, "thread.md"), "w") as f:
        f.write(value.replace(" | ", "\n") + "\n")


# ---- recall: full text search ----

def connect(state):
    os.makedirs(state, exist_ok=True)
    c = sqlite3.connect(os.path.join(state, "recall.db"))
    c.execute("create virtual table if not exists recall using fts5(source unindexed, day unindexed, body, "
              "tokenize='unicode61 remove_diacritics 2')")
    c.execute("create table if not exists seen (source text primary key, sig text)")
    return c


def note_files(vault):
    out = []
    for path in glob.glob(os.path.join(vault, "**", "*.md"), recursive=True):
        rel = os.path.relpath(path, vault)
        top = rel.split(os.sep)
        if path.endswith(".local.md") or any(p.startswith(".") for p in top) or SKIP_DIRS & set(top):
            continue
        if top[:2] == ["00_inbox", "telegram"]:
            continue
        out.append(path)
    return out


def index(vault):
    state = state_dir(vault)
    c = connect(state)
    added = 0
    # Chat is append-only: continue after the last line that was indexed
    chat = os.path.join(state, "chat.jsonl")
    try:
        with open(chat) as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    row = c.execute("select sig from seen where source='chat'").fetchone()
    start = int(row[0]) if row and int(row[0]) <= len(lines) else 0
    if start == 0:
        c.execute("delete from recall where source='chat'")
    for line in lines[start:]:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        c.execute("insert into recall values ('chat', ?, ?)",
                  (d.get("ts", "")[:10], f"User: {d.get('user', '')}\nAgent: {d.get('claude', '')}"))
        added += 1
    c.execute("insert or replace into seen values ('chat', ?)", (str(len(lines)),))
    # Markdown files are re-read when they changed, split at headings so a hit is a small passage
    files = [os.path.join(state, "diary.md")] + note_files(vault)
    names = set()
    for path in files:
        if not os.path.isfile(path):
            continue
        rel = os.path.relpath(path, vault)
        names.add(rel)
        sig = str(os.path.getmtime(path))
        row = c.execute("select sig from seen where source=?", (rel,)).fetchone()
        if row and row[0] == sig:
            continue
        c.execute("delete from recall where source=?", (rel,))
        for part in re.split(r"\n(?=##+ )", read(path)):
            if part.strip():
                m = re.search(r"\b(20\d\d-\d\d-\d\d)\b", part)
                c.execute("insert into recall values (?, ?, ?)", (rel, m.group(1) if m else "", part[:8000]))
                added += 1
        c.execute("insert or replace into seen values (?, ?)", (rel, sig))
    for (rel,) in c.execute("select source from seen where source != 'chat'").fetchall():
        if rel not in names:  # the file was deleted or moved
            c.execute("delete from recall where source=?", (rel,))
            c.execute("delete from seen where source=?", (rel,))
    c.commit()
    total = c.execute("select count(*) from recall").fetchone()[0]
    c.close()
    return added, total


def match_terms(query):
    words = re.findall(r'"[^"]+"|[\w*]+', query)
    return [w if w.startswith('"') else '"' + w.rstrip("*") + '"' + ("*" if w.endswith("*") else "")
            for w in words]


def search(vault, query, limit=8):
    # Every word is a term. All words first, any word if nothing matches. Returns (day, source, excerpt) rows.
    # Index first: it only reads what is new, and without it today's chat stays unsearchable until the night
    # (seen 2026-12-14: a purchase made in the morning was "not in my notes" by the evening)
    index(vault)
    c = connect(state_dir(vault))
    terms, rows = match_terms(query), []
    for q in (" ".join(terms), " OR ".join(terms)):
        if not q:
            break
        try:
            rows = c.execute("select day, source, snippet(recall, 2, '[', ']', ' ... ', 30) from recall "
                             "where recall match ? order by bm25(recall) limit ?", (q, limit)).fetchall()
        except sqlite3.OperationalError:
            rows = []
        if rows:
            break
    c.close()
    return [(d or "n.d.", s, " ".join(x.split())) for d, s, x in rows]


def main(argv):
    vault = os.path.expanduser(os.environ.get("VAULT_DIR") or os.getcwd())
    if argv[:1] == ["index"]:
        added, total = index(vault)
        print(f"indexed {added} new or changed pieces, {total} in total")
    elif argv[:1] == ["search"] and len(argv) > 1:
        rows = search(vault, " ".join(argv[1:]))
        print("\n".join(f"- {d} | {s} | {x}" for d, s, x in rows) if rows else "Nothing found.")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
