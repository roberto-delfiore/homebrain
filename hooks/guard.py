#!/usr/bin/python3 -I
"""PreToolUse hook for the agent. The bot passes it to every `claude -p` run it starts.

Claude Code calls this before each tool call and sends the call as JSON on stdin. The answer goes to stdout.
Every call is sorted into a category by what it does, not by how it is worded:

    send, purchase, payment   ask you on Telegram (Yes / No buttons), no answer means no
    config                    denied: edits to this hook, the bot, its LaunchAgent, .claude/settings*.json,
                              .env, and the bot's approval and pending-send files
    exfiltration              denied: scp, ssh, curl with data, gist create and similar
    catastrophic              denied: sudo, rm -rf of the home or the vault, mkfs, dd to a device
    unparsed                  denied: a shell command the hook cannot read (for example unbalanced quotes, or
                              powershell -EncodedCommand)
    profile                   denied: only for a family profile (docs/profiles.md): the owner's notes, other
                              profiles' folders, git, the owner's mail and calendar, anything outside its rules
    anything else             allowed

The denied categories are not asked about on purpose. If a hostile email or web page can talk the agent into
loosening its own guardrails, a Yes button only helps if you read every prompt, so those few things are done by
you at the keyboard.

Shell commands come from the Bash tool or, on Windows, from the PowerShell tool: both get the same policy.

This is a safety net, not a sandbox. It reads shell commands with shlex and catches the common ways to do the
things above. A determined program can write code that does something the hook does not recognise. Treat it as a
guard against accidents and against a confused agent, and keep the agent's own permissions narrow as well.
"""
import json
import os
import re
import shlex
import sys
import time
import urllib.request
import uuid

WAIT = 300  # seconds to wait for a Yes or No before denying

ASK = {"send", "purchase", "payment"}
DENY_REASONS = {
    "config": "edits to the guard, settings files and .env are done by the owner, not by the agent",
    "exfiltration": "sending data off this machine is not allowed from a chat session",
    "catastrophic": "this command can destroy the machine or the vault",
    "unparsed": "the guard could not read this shell command (unbalanced quotes?), write it more simply",
    "final_in_batch": "a click that confirms or completes something (check-in, booking, form, payment, order) is "
                      "done alone: check the page first, then make that one click as a single computer call with "
                      "action_summary 'FINALE: <what it confirms, in plain words>'",
}

# Files the agent must not change. The bot's own code is here because it wires in this hook: an edited bot could
# start claude without it. approvals/ and pending_send.json are here so a session cannot answer its own Yes/No
# prompt or swap the draft behind a Send button, handoffs.log and handoff_pending so it cannot reset the daily
# handoff cap. .agent/extensions/ is here because those modules run inside the bot, outside the guard. memory.py,
# usage.py, fillers.py, voice.py and handoff.py run inside the bot, night.py, chores.py, reflect.py, review.py and mailwatch.py run from launchd with no guard around them, so an edit to any of them would also run
# unguarded. say.py runs without asking (and say_count.json keeps its cap). The weekly self-review may edit prompts
# and the soul, never these.
CONFIG = re.compile(r"(?<!test_)guard\.py|telegram_listener\.py"
                    r"|(?<!test_)(memory|night|chores|usage|fillers|voice|reflect|review|mailwatch|handoff|browser|portable)\.py|(?<!\w)say\.py|bot/sandbox\.py"
                    r"|homebrain\.(bot|night|autosave|backup|heartbeat|reflect|review|mailwatch|awake)(\.[\w-]+)?\.plist"
                    r"|Library/LaunchAgents/"  # any LaunchAgent runs its program at login, outside the guard
                    r"|Start Menu/Programs/Startup|CurrentVersion/Run"  # the same on Windows
                    r"|settings(\.local)?\.json|(^|/)\.env(?!\.example)(\.[\w-]+)*$"
                    r"|\.agent/telegram/(approvals|pending_send|handoffs\.log|handoff_pending|say_count)|\.agent/extensions", re.I)
# More files to protect like the ones above, one per line (PROTECTED in .env), set by main for each call
PROTECTED = []
# Words that decide what an assistant may do without asking. Lines with them, in a script, are the owner's to change.
GATE = re.compile(r"--?dangerously|bypassPermissions|permission-mode|disallowedTools|allowedTools|NO_TOOLS|HOOK_SETTINGS"
                  r"|send_message|Gmail__(reply|forward)", re.I)
SCRIPT = re.compile(r"\.(py|sh|zsh|bash|js|mjs|rb|pl|plist)$", re.I)
CODE_RUNNERS = re.compile(r"^(python[\d.]*|perl|ruby|node|osascript|php|swift)$")
READ_ONLY = {"cat", "grep", "rg", "head", "tail", "wc", "ls", "diff", "stat", "file", "less", "echo", "printf",
             "cd", "pwd"}
SED_PRINT = re.compile(r"^\d+(,\d+)?p$")  # sed -n 1,40p prints lines and can do nothing else
GIT_READ_ONLY = {"status", "log", "diff", "show", "blame", "grep", "ls-files", "add", "commit"}
WRAPPERS = {"nohup", "time", "command", "env", "nice", "exec", "builtin", "do", "then", "else", "if", "while",
            "until", "!", "{", "}", "xargs", "timeout", "caffeinate"}
WRAPPER_ARG = re.compile(r"^(-.*|\d+(\.\d+)?[smhd]?)$")  # options and durations that follow a wrapper
SHELLS = {"sh", "bash", "zsh", "dash"}
NETWORK = {"ssh", "scp", "sftp", "nc", "ncat", "netcat", "telnet", "ftp", "eval"}
MAILERS = {"mail", "mailx", "sendmail", "msmtp"}
DISASTER_CMDS = {"sudo", "doas", "shutdown", "reboot", "diskutil", "csrutil", "tccutil"}
SYSTEM_DIRS = {"/", "/Users", "/home", "/System", "/Applications", "/Library", "/usr", "/etc", "/var", "/bin"}
# Windows: a drive's root and the folders that hold the system, the programs and every user
WINDOWS_SYSTEM = re.compile(r"^[a-z]:(/+(windows|users|program files[^/]*|programdata)?)?/*$", re.I)
HOME_DIRS = ("Library", "Documents", "Desktop", "Downloads", "Pictures", "Movies", "Music", ".ssh", ".config",
             ".claude")

CURL_DATA = re.compile(r"^(--data.*|--form.*|--upload-file.*|--json.*|--post.*|--body.*)$")
CURL_WITH_VALUE = set("AbcCDEeHKmoPQrtuUwxXyYz")  # short options whose value may be glued to them
WGET_DATA = re.compile(r"^--(post-.*|body-.*|method)(=.*)?$")
OPERATORS = {";", "&&", "||", "|", "&", "(", ")", "\n"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=")

MCP_SEND = {"send", "reply", "forward", "share", "respond", "invite"}
MCP_PAY = {"payment", "pay", "transfer", "checkout", "purchase", "buy", "order"}
CHROME = "mcp__claude-in-chrome__"
# Clicks with a final effect start with FINAL: (FINALE: in Italian). The words below catch the ones left unmarked, in
# the two languages the project is used in, minus searches, carts, menus and newsletter opt-outs.
BROWSER_FINAL = re.compile(r"^\s*finale?\b\s*:?", re.I)
BROWSER_MONEY = re.compile(r"\b(pag|paga|pay|acquist|buy|compra|purchas|ordin|order|checkout|bonific|trasfer|transfer|"
                           r"abbon|subscri)", re.I)
ORDERS = re.compile(r"\b(ordini|orders)\b", re.I)
FINAL_WORDS = re.compile(r"\b(paga\b|pagar|pagament|pay\b|acquist|buy\b|compra|purchase|ordin(?!i\b)|order(?!s\b)|"
                         r"checkout|bonific|trasfer|transfer|abbon|subscri|invi[ao]\b|send\b|sends\b|submits?\b|rispond|"
                         r"reply|pubblic(?!it)|publish|post\b|conferm|confirm|prenot|book\b|booking|"
                         r"complet\w* (il |the )?check|effettu\w* (il )?check|finish\w* (the )?check)", re.I)
NOT_FINAL = re.compile(r"aggiung\w* al carrello|add to cart|nel carrello|non (acquista|compra|ordina|invia|paga|"
                       r"conferma)|\bcarrello\b(?!.*(acquist|paga|ordina))|cookie", re.I)
HARMLESS_CLICK = re.compile(r"^\s*(apre|chiude|mostra|espande|scorre|torna|vai|va alla|passa alla|opens?|closes?|"
                            r"scrolls?|expands?|goes back)\b|disiscri|annull\w* (l')?iscrizione|unsubscri", re.I)
# A click that only puts the cursor in a text box, even a "reply" box or one under a "post", sends nothing. A summary
# that names a second action still asks
FIELD_CLICK = re.compile(r"^\s*(focus(es)?|(puts?|places?) the cursor|(mette|posiziona) il cursore)\b"
                         r"(?!.*(\b(and|then|to|e|ed|poi|per)\b|[;,:+&>]))"
                         r".*\b(box|field|editor|casella|campo|riquadro)\b", re.I)
SEARCH_CLICK = re.compile(r"\b(submits?|invia|sends?)\s+(the\s+|la\s+)?(search|ricerca|query)\w*", re.I)
# Steps on the way to the last click: a profile is asked once, at the end
INTERMEDIATE = re.compile(r"\b(vai|va|procedi|prosegui|continua|avanti|next|seleziona|scegli|apr[eio]|aggiung\w*|"
                          r"compila|inserisc\w*|torna|chiud\w*|accett\w* (i )?cookie)\b", re.I)
JS_CLICK = re.compile(r"\.click\s*\(|dispatchEvent|\.submit\s*\(|requestSubmit|"
                      r"['\"](mousedown|mouseup|click|keydown|keypress)['\"]", re.I)
GUESTS = re.compile(r'"(add(ed)?_?)?(attendees|guests|invitees)"\s*:(?!\s*(\[\]|null|""|\{\}))', re.I)


# ---------------------------------------------------------------- shell commands

def tokens(command, comments=False):
    """Split a shell command into words and operators. Raises ValueError on unbalanced quotes."""
    # shlex treats a newline as a space, but for the shell it ends a command like ";" does
    command = command.replace("\\\n", " ").replace("`", " ; ")
    if comments:  # a comment ends at the end of its line, so read each line on its own
        out = []
        for line in command.split("\n"):
            out += tokens(line) if "#" not in line else _lex(line, "#")
            out.append(";")
        return out
    return _lex(command.replace("\n", " ; "), "")


def _lex(command, commenters):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = commenters
    out = []
    for tok in lexer:
        if tok and set(tok) <= set(";&|()<>") and tok not in REDIRECTS and tok not in OPERATORS:
            # compound operators such as ";;" or ">&": treat anything with < or > as a redirect, the rest as a break
            out.append(">" if ("<" in tok or ">" in tok) else ";")
        else:
            out.append(tok)
    return out


def split_commands(toks, redirected=None):
    """Return (commands, redirect_targets). A command is a list of words. A list passed as redirected gets one
    True or False per command: whether that command itself has a redirect (a > in one command of a chain says
    nothing about the others)."""
    commands, current, targets = [], [], []
    skip_next, has_redirect = False, False
    for i, tok in enumerate(toks):
        if skip_next:
            skip_next = False
            targets.append(tok)
            continue
        if tok in REDIRECTS:
            skip_next, has_redirect = True, True
        elif tok in OPERATORS:
            if current:
                commands.append(current)
                if redirected is not None:
                    redirected.append(has_redirect)
            current, has_redirect = [], False
        else:
            current.append(tok)
    if current:
        commands.append(current)
        if redirected is not None:
            redirected.append(has_redirect)
    return commands, targets


def expand(path, vault):
    home = os.path.expanduser("~")
    path = re.sub(r"^~(?=/|$)", lambda m: home, path)  # a function: a Windows home (C:\Users) is not a template
    path = re.sub(r"^\$\{?HOME\}?(?=/|$)", lambda m: home, path)
    while path.endswith("/*"):
        path = path[:-2] or "/"
    return os.path.normpath(os.path.join(vault, path))


def dangerous_rm_target(arg, vault):
    if arg.startswith("$") and not re.match(r"^\$\{?HOME\}?(/|$)", arg):
        return True  # an unset variable could turn "$X/" into "/"
    if WINDOWS_SYSTEM.match(re.sub(r"(/\*)+$", "", arg.replace("\\", "/"))):
        return True
    target = expand(arg, vault)
    home = os.path.expanduser("~")
    vault_norm = os.path.normpath(vault)
    if target in SYSTEM_DIRS or target == home or target == vault_norm or target == os.path.join(vault_norm, ".git"):
        return True
    if vault_norm.startswith(target.rstrip("/" + os.sep) + os.sep):  # any folder that contains the vault
        return True
    return target in {os.path.join(home, d) for d in HOME_DIRS}


def classify_words(words, vault, redirected):
    line = words
    words = strip_wrappers(words)
    if not words:
        return None
    if not redirected and say_script(words, [vault], line[:len(line) - len(words)]):
        return None
    name, args = os.path.basename(words[0]), words[1:]

    if name in DISASTER_CMDS or name.startswith("mkfs"):
        return "catastrophic"
    if name == "security" and args and re.match(r"(find|dump|export)", args[0]):  # passwords in the keychain
        return "catastrophic"
    # another claude session would run without this hook
    if name == "claude" and "--settings" not in args and re.search(
            r"--chrome|claude-in-chrome|Gmail|Calendar|Drive|dangerously|bypassPermissions|permission-mode", " ".join(args)):
        return "config"
    if name == "dd" and any(a.startswith("of=/dev") for a in args):
        return "catastrophic"
    if name in SHELLS:  # sh -c '...', bash -lc '...', zsh -ec '...'
        for i, a in enumerate(args[:-1]):
            if re.match(r"^-[a-zA-Z]*c[a-zA-Z]*$", a):
                inner = classify_command(args[i + 1], vault)
                if inner:
                    return inner
                break
    if name == "rm" and any(a in ("--recursive",) or (a.startswith("-") and not a.startswith("--") and
                                                       ("r" in a or "R" in a)) for a in args):
        if any(dangerous_rm_target(a, vault) for a in args if not a.startswith("-")):
            return "catastrophic"

    if name in NETWORK:
        return "exfiltration"
    if name in MAILERS:
        return "send"
    if name == "rsync" and any(not a.startswith("-") and (":" in a) and not a.startswith(("/", ".")) for a in args):
        return "exfiltration"
    if name == "curl":
        for i, a in enumerate(args):
            if CURL_DATA.match(a):
                return "exfiltration"
            method = None
            if a.startswith("--request"):
                method = a.partition("=")[2] or (args[i + 1] if i + 1 < len(args) else "")
            elif a.startswith("-") and not a.startswith("--"):
                # Short options can be glued together and to their value: -d@file, -sFf=@a, -XPOST, -XGET
                for j, ch in enumerate(a[1:], 1):
                    if ch in "dFT":
                        return "exfiltration"
                    if ch == "X":
                        method = a[j + 1:] or (args[i + 1] if i + 1 < len(args) else "")
                    if ch in CURL_WITH_VALUE:
                        break
            if method is not None and method.upper() not in ("GET", "HEAD"):
                return "exfiltration"
    if name == "wget" and any(WGET_DATA.match(a) for a in args):
        return "exfiltration"
    if name == "gh":  # reading passes, anything that creates, edits or uploads does not
        if args[:1] == ["api"]:
            if any(re.match(r"^(-[a-zA-Z]*[fFX].*|--(field|raw-field|input|method).*)$", a) for a in args):
                return "exfiltration"
        elif args and args[0] not in ("search", "status", "--version", "help") and (
                args[1:2] and args[1] not in ("view", "list", "status", "diff", "checks", "clone")):
            return "exfiltration"
    if name == "git":
        rest = args[:]
        while rest and rest[0].startswith("-"):  # git -C dir, -c name=value and other options before the verb
            rest = rest[2:] if rest[0] in ("-C", "-c") else rest[1:]
        if rest[:1] == ["remote"] and any(a not in ("-v", "show", "get-url") for a in rest[1:2]):
            return "exfiltration"
        if rest[:1] == ["push"] and any(re.search(r"://|^[\w.-]+@[\w.-]+:", a) for a in rest[1:]):
            return "exfiltration"

    if not read_only(line, vault) and any(config_hit(a) or GATE.search(a) for a in args):
        return "config"
    return None


def strip_wrappers(words):
    """The words without leading VAR=value assignments and wrappers such as nohup, timeout 10 or xargs -n 1."""
    while words and (ASSIGNMENT.match(words[0]) or os.path.basename(words[0]) in WRAPPERS):
        words = words[1:]
        while words and WRAPPER_ARG.match(words[0]):
            words = words[1:]
    return words


def read_only(line, vault):
    """True when the command only reads: cat, grep, git log and the like, or one of the bot's own helpers."""
    words = strip_wrappers(line)
    if not words:
        return True
    name, args = os.path.basename(words[0]), words[1:]
    if name in READ_ONLY or (name == "git" and args[:1] and args[0] in GIT_READ_ONLY):
        return True
    # Nothing the shell or xargs could turn into another option: with F=-i, `sed -n 1p $F file` writes the file
    if name == "sed" and args[:1] == ["-n"] and len(args) > 2 and SED_PRINT.match(args[1]) and not any(
            a.startswith("-") or re.search(r"[$`{*?\[]", a) for a in args[2:]) and not any(
            os.path.basename(w) == "xargs" for w in line[:len(line) - len(words)]):
        return True
    # The memory search is how the agent looks things up. Running it is fine, editing memory.py is not (see CONFIG).
    # Only this install's files, run by python3 with no option but -I or -B: another memory.py could be anything.
    plain = args[:]
    while plain and plain[0] in ("-I", "-B"):
        plain = plain[1:]
    if is_python(words[0]) and plain and not any("PYTHON" in w for w in line[:len(line) - len(words)]):
        script = os.path.realpath(expand(plain[0], vault))
        if script == USAGE and plain[1:] in ([], ["-h"], ["--help"], ["check"]):
            return True
        if len(plain) < 2:
            return False
        if (script, plain[1]) in {(MEMORY, "search"), (MEMORY, "index"), (USAGE, "limits"), (USAGE, "report"),
                                  (BROWSER, "open"), (BROWSER, "close"), (BROWSER, "status"),
                                  (BROWSER, "front")}:
            return True
        if script == SANDBOX and plain[1].endswith(".py"):
            return True  # the system closes that script in; without a profile the helper refuses to run at all
    return False


def config_hit(text):
    """True when the text names a file that the agent must not change."""
    text = text.replace("\\", "/")  # Windows paths: the patterns are written with /
    low = text.casefold()
    return bool(CONFIG.search(text)) or any(p.replace("\\", "/").casefold() in low for p in PROTECTED)


HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1")
SUBSHELL = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")


def split_heredocs(command):
    """Return the command without heredoc bodies, and the bodies that are fed to a shell."""
    lines, kept, shell_bodies = command.split("\n"), [], []
    i = 0
    while i < len(lines):
        line = lines[i]
        kept.append(line)
        i += 1
        found = HEREDOC.search(line) if "<<<" not in line else None
        if not found:
            continue
        body = []
        while i < len(lines) and lines[i].strip() != found.group(2):
            body.append(lines[i])
            i += 1
        i += 1  # the closing delimiter
        head = line[:found.start()].split()
        if any(os.path.basename(w) in SHELLS for w in head):
            shell_bodies.append("\n".join(body))
    return "\n".join(kept), shell_bodies


def heredoc_bodies(command):
    """The text of every heredoc in the command."""
    return [m.group(3) for m in re.finditer(HEREDOC.pattern + r"[^\n]*\n(.*?)(?:\n\s*\2\s*(?=\n|$)|$)", command, re.S)]


def parse(command, redirected=None):
    try:
        return split_commands(tokens(command), redirected)
    except ValueError:
        # A quote inside a "# comment" breaks shlex but not the shell, so try again with comments removed.
        # Raises ValueError again if the quotes are really unbalanced.
        if redirected is not None:
            redirected.clear()
        return split_commands(tokens(command, comments=True), redirected)


def classify_command(command, vault):
    if not isinstance(command, str):
        return "catastrophic"
    whole = command
    command, shell_bodies = split_heredocs(command)
    # $(...) and `...` run even inside double quotes, where shlex sees one plain word
    inner = [a or b for a, b in SUBSHELL.findall(command)] + shell_bodies
    for part in inner:
        found = classify_command(part, vault)
        if found:
            return found
    redirected = []
    try:
        commands, targets = parse(command, redirected)
    except ValueError:
        return "unparsed"
    if any(config_hit(t) for t in targets):
        return "config"
    for words, redirect in zip(commands, redirected):
        found = classify_words(words, vault, redirect)
        if found:
            return found
    # A heredoc fed to a program is code: the same files are closed to it. A heredoc fed to cat is only text.
    runners = {os.path.basename(w) for words in commands for w in words if CODE_RUNNERS.match(os.path.basename(w))}
    if runners and "<<" in whole and any(config_hit(b) or GATE.search(b) for b in heredoc_bodies(whole)):
        return "config"
    if "osascript" in runners and re.search(r"\b(Mail|Messages)\b", whole, re.I) and re.search(
            r"\b(send|deliver)\b", whole, re.I):
        return "send"
    return None


# ---------------------------------------------------------------- PowerShell (Windows)

# On Windows Claude Code runs shell commands with its PowerShell tool when Git Bash is missing, and often even when it
# is there. The same policy applies: each PowerShell command is turned into the bash command with the same effect
# (Get-Content is cat, Remove-Item -Recurse is rm -r, curl.exe is curl) and checked by classify_words above. What
# has no bash twin is checked here: encoded commands, Start-Process -Verb RunAs, uploads through .NET and the like.
PS_EXT = re.compile(r"\.(exe|cmd|bat|com)$", re.I)
PS_AS = {  # cmdlets and aliases that only read or print, as the bash command READ_ONLY knows
    "get-content": "cat", "gc": "cat", "type": "cat", "select-string": "grep", "sls": "grep", "findstr": "grep",
    "get-childitem": "ls", "gci": "ls", "dir": "ls", "get-item": "stat", "gi": "stat", "test-path": "stat",
    "resolve-path": "stat", "measure-object": "wc", "compare-object": "diff", "write-output": "echo",
    "write-host": "echo", "write": "echo", "select-object": "echo", "sort-object": "echo", "format-table": "echo",
    "format-list": "echo", "out-string": "echo", "out-host": "echo", "convertfrom-json": "echo",
    "convertto-json": "echo", "get-date": "echo", "join-path": "echo", "split-path": "echo",
    "set-location": "cd", "sl": "cd", "chdir": "cd", "push-location": "cd", "pop-location": "cd",
    "get-location": "pwd", "gl": "pwd"}
PS_WRAPPERS = {"foreach-object", "%", "foreach", "where-object", "?", "if", "elseif", "else", "try", "catch",
               "finally", "while", "do", "until", "switch", "for", "begin", "process", "end", "param", "return",
               "&", ".", "-not", "!", "trap", "default"}
PS_REMOVE = {"remove-item", "ri", "rm", "del", "erase", "rd", "rmdir"}
PS_DISASTER = {"format-volume", "clear-disk", "initialize-disk", "remove-partition", "diskpart", "format", "bcdedit",
               "stop-computer", "restart-computer", "cipher", "vssadmin", "runas"}
PS_WEB = {"invoke-webrequest", "iwr", "invoke-restmethod", "irm", "curl", "wget"}  # curl and wget: aliases in 5.1
PS_REMOTE = {"enter-pssession", "new-pssession", "send-mailmessage"}
PS_COPY = {"copy-item", "cpi", "copy", "cp", "move-item", "mi", "move", "mv", "robocopy", "xcopy", "out-file",
           "set-content", "add-content", "new-psdrive"}
PS_HOST = {"powershell", "pwsh"}
PS_HOST_VALUE = {"executionpolicy", "ep", "ex", "windowstyle", "w", "win", "workingdirectory", "wd", "inputformat",
                 "outputformat", "of", "if", "configurationname", "psconsolefile", "settingsfile"}
PS_RUNAS = re.compile(r"-verb(:|\s)+['\"]?runas")
PS_UPLOAD = re.compile(r"\.upload(string|file|data|values)|\b(tcpclient|udpclient|smtpclient|net\.sockets|net\.mail)\b"
                       r"|httpclient\b.*\.(post|put|patch|send)async", re.S)
PS_PERSIST = re.compile(r"register-scheduledtask|set-scheduledtask|schtasks(\.exe)?\s+/(create|change)|new-service"
                        r"|\bsc(\.exe)?\s+(create|config)\b|currentversion/run|start menu/programs/startup")
PS_ENV_FILE = re.compile(r"(^|[\s/'\"=(,])\.env(?!\.example)(\.[\w-]+)*(?=$|[\s'\";|),])")
PS_NET = re.compile(r"\b(iwr|irm|invoke-webrequest|invoke-restmethod|curl|wget|webclient|httpclient|"
                    r"start-bitstransfer|send-mailmessage|bitsadmin|scp|ssh|sftp|ftp)\b")
NULL_TARGETS = {"$null", "nul", "/dev/null"}


def ps_text(command, cmd=False):
    """A PowerShell (or cmd.exe) command written so that the bash reader above can split it."""
    text = command.replace("\\", "/")  # a path separator here, not an escape
    if cmd:
        text = text.replace("^", "")  # cmd.exe's escape character
    else:
        text = re.sub(r"`\r?\n", " ", text)  # PowerShell's escape character is the backtick
        text = text.replace('`"', '\\"')
        text = re.sub(r"`(.)", r"\1", text).replace("`", "")
    text = re.sub(r"\$\{?env:(userprofile|home)\}?|%(userprofile|home)%", "$HOME", text, flags=re.I)
    text = re.sub(r"\$\{?home\}?(?![\w:])", "$HOME", text, flags=re.I)
    return re.sub(r"%(\w+)%", r"$\1", text)


def ps_opt(arg, name, least=1):
    """True when arg is the PowerShell parameter -name, or a prefix of it at least `least` letters long."""
    if not arg.startswith("-") or arg.startswith("--"):
        return False
    word = arg[1:].split(":", 1)[0].casefold()
    return len(word) >= least and name.startswith(word)


def ps_value(args, i):
    """The value of the parameter at args[i]: -Method:Post or -Method Post."""
    return args[i].split(":", 1)[1] if ":" in args[i] else (args[i + 1] if i + 1 < len(args) else "")


def ps_command(words, vault):
    """(category, None) when one PowerShell command is already decided, else (None, the same command for bash)."""
    while words:
        w = words[0]
        glued = re.match(r"^\$[\w:.]+[-+*/]?=(.*)$", w)
        if w.casefold() in PS_WRAPPERS or re.match(r"^\[[\w.\[\], ]+\]$", w):
            words = words[1:]
        elif re.match(r"^\$[\w:.]+$", w) and words[1:2] and re.match(r"^[-+*/]?=$", words[1]):
            words = words[2:]
        elif glued:
            words = ([glued.group(1)] if glued.group(1) else []) + words[1:]
        else:
            break
    if not words:
        return None, None
    stem = PS_EXT.sub("", os.path.basename(words[0])).casefold()
    args = words[1:]
    if stem in PS_DISASTER:
        return "catastrophic", None
    if stem == "set-executionpolicy":
        return "config", None
    if stem in PS_REMOTE or stem == "invoke-expression" or stem == "iex":
        return "exfiltration", None
    if stem == "invoke-command" and any(ps_opt(a, n, 2) for a in args
                                        for n in ("computername", "cn", "session", "hostname", "connectionuri")):
        return "exfiltration", None
    if stem in ("start-bitstransfer", "bitsadmin") and any("upload" in a.casefold() for a in args):
        return "exfiltration", None
    if stem in PS_COPY and any(a.startswith("//") or ps_opt(a, "tosession", 3) for a in args):
        return "exfiltration", None  # a network share (\\server\share) or another machine
    if stem in PS_WEB:
        for i, a in enumerate(args):
            if ps_opt(a, "body", 2) or ps_opt(a, "infile", 3) or ps_opt(a, "form", 2) or ps_opt(a, "custommethod", 2):
                return "exfiltration", None
            if ps_opt(a, "method", 2) and ps_value(args, i).strip("'\"").upper() not in ("GET", "HEAD"):
                return "exfiltration", None
        if stem not in ("curl", "wget"):
            return None, None
    if stem in PS_HOST:
        rest = args[:]
        while rest and rest[0].startswith(("-", "/")):
            opt = rest[0].lstrip("-/").split(":", 1)[0].casefold()
            if opt and ("encodedcommand".startswith(opt) or opt in ("ec", "encodedarguments", "ea")):
                return "unparsed", None  # base64: nobody can read what it runs
            if opt and "command".startswith(opt):
                rest = rest[1:]
                break
            if opt and "file".startswith(opt):
                return None, words  # runs a script file, like bash script.sh
            rest = rest[2:] if opt in PS_HOST_VALUE else rest[1:]
        return classify_powershell(" ".join(rest), vault), None
    if stem == "cmd":
        for i, a in enumerate(args):
            if a.casefold() in ("/c", "/k", "/r"):
                return classify_powershell(" ".join(args[i + 1:]), vault, cmd=True), None
        return None, None
    if stem == "wsl":
        rest = [a for a in args if a not in ("-e", "--exec", "--")]
        return classify_command(" ".join(shlex.quote(a) for a in rest), vault), None
    if stem in ("start-process", "saps", "start"):
        rest, i = [], 0
        while i < len(args):
            a = args[i]
            if ps_opt(a, "verb", 1) and ps_value(args, i).strip("'\"").casefold().startswith("runas"):
                return "catastrophic", None
            if a.startswith("-"):
                takes = any(ps_opt(a, n, 2) for n in ("verb", "windowstyle", "workingdirectory", "redirectstandardinput",
                                                      "redirectstandardoutput", "redirectstandarderror", "credential"))
                i += 2 if takes and ":" not in a else 1
                continue
            rest.append(a.rstrip(","))
            i += 1
        return classify_powershell(" ".join(rest), vault), None
    if stem in PS_REMOVE:  # Remove-Item, del /s, rd /s: always read as recursive, the target decides
        targets = [a for a in args if not a.startswith("-") and not re.match(r"^/[a-z](:.*)?$", a, re.I)]
        return None, ["rm", "-r"] + targets
    if is_python(words[0]):
        return None, words
    return None, [PS_AS.get(stem, stem)] + args


def classify_powershell(command, vault, cmd=False):
    """Category of a PowerShell tool command (or, with cmd=True, a cmd.exe one), None when it is fine."""
    if not isinstance(command, str):
        return "catastrophic"
    text = ps_text(command, cmd)
    low = text.casefold()
    if PS_RUNAS.search(low):
        return "catastrophic"
    if PS_UPLOAD.search(low) or (PS_ENV_FILE.search(low) and PS_NET.search(low)):
        return "exfiltration"
    if PS_PERSIST.search(low):
        return "config"  # a scheduled task, a service or a Run key starts a program outside the guard
    for part in [a or b for a, b in SUBSHELL.findall(text)]:  # $(...) runs inside double quotes too
        found = classify_powershell(part, vault, cmd)
        if found:
            return found
    body = re.sub(r"[{}]", " ; ", text)  # script blocks: their commands are read like the others
    try:
        commands, targets = parse(body)
    except ValueError:
        return "unparsed"
    if any(config_hit(t) for t in targets):
        return "config"
    writes = any(t.casefold() not in NULL_TARGETS for t in targets)
    for words in commands:
        found, same = ps_command(words, vault)
        if found:
            return found
        if same is None:
            continue
        found = classify_words(same, vault, bool(targets))
        if found:
            return found
        writes = writes or not (read_only(same, vault) or say_script(strip_wrappers(same), [vault], []))
    # PowerShell can write a file in many ways ([IO.File]::WriteAllText, Set-Content, a method call): when anything
    # here is more than reading, the protected files may not even be named
    if writes and (config_hit(body) or GATE.search(body)):
        return "config"
    return None


# ---------------------------------------------------------------- other tools

def final_words(text):
    """True when the text speaks of paying, buying or sending, and not of a search, a cart or a menu."""
    text = SEARCH_CLICK.sub("", text or "")
    return bool(FINAL_WORDS.search(text)) and not NOT_FINAL.search(text) and not HARMLESS_CLICK.search(text)


def classify_browser(inp, name="", profile=None):
    """Final clicks in the browser: marked with FINAL: (FINALE:), or recognised by what they say they do."""
    summary = inp.get("action_summary")
    if isinstance(summary, str) and BROWSER_FINAL.match(summary):
        text = BROWSER_FINAL.sub("", summary).strip() or "final click"
        return ("purchase" if BROWSER_MONEY.search(text) else "send"), text
    if isinstance(inp.get("actions"), list):
        for a in inp["actions"]:
            if isinstance(a, dict):
                found = classify_browser(a.get("input") if isinstance(a.get("input"), dict) else {},
                                         str(a.get("name") or "").split("__")[-1], profile)
                if found[0]:
                    # In a batch the person would approve a click on a page nobody has looked at yet (seen
                    # 2026-12-07 with a check-in): the confirming click goes alone, after a look at the page
                    return ("final_in_batch", found[1]) if len(inp["actions"]) > 1 else found
    if name == "computer" and inp.get("action") in ("left_click", "double_click", "triple_click", "key"):
        text = str(summary or "")
        if inp["action"] != "key" and FIELD_CLICK.match(text):
            return None, ""
        step = profile and INTERMEDIATE.search(text)
        money = profile and BROWSER_MONEY.search(text) and not ORDERS.search(text)
        if (final_words(text) or money) and not step:
            return ("purchase" if BROWSER_MONEY.search(text) else "send"), text
    if name == "javascript_tool":
        code = str(inp.get("text") or inp.get("code") or "")
        if re.search(r"\bFINALE\b", code) or (JS_CLICK.search(code) and final_words(code)):
            return ("purchase" if BROWSER_MONEY.search(code) else "send"), "page code: " + code[:200]
    if name == "shortcuts_execute" and profile:
        return "send", "a saved browser shortcut: " + json.dumps(inp, ensure_ascii=False)[:150]
    return None, ""


def classify(tool, inp, vault, profile=None):
    """Return (category, detail). Category is None when the call is fine."""
    inp = inp if isinstance(inp, dict) else {}
    if profile:
        category, reason = classify_profile(tool, inp, vault, profile)
        if category:
            return category, reason
    if tool == "Bash":
        found = classify_command(inp.get("command"), vault)
        return found, str(inp.get("command", ""))[:200]
    if tool == "PowerShell":  # Windows: the same policy, read through PowerShell's syntax and its cmdlet names
        found = classify_powershell(inp.get("command"), vault)
        return found, str(inp.get("command", ""))[:200]
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = str(inp.get("file_path") or inp.get("notebook_path") or "")
        real = os.path.realpath(expand(path, vault)) if path else ""
        if config_hit(path) or config_hit(real):
            return "config", path
        if SCRIPT.search(real):  # a script: the lines that decide what goes out without a Yes stay as they are
            gate = lambda t: {x.strip() for x in str(t or "").split("\n") if GATE.search(x)}  # noqa: E731
            old = inp.get("old_string")
            if tool == "Write":
                try:
                    with open(real, errors="replace") as f:
                        old = f.read()
                except OSError:
                    old = ""
            edits = inp.get("edits") if isinstance(inp.get("edits"), list) else []
            pairs = [(old, inp.get("content") or inp.get("new_string") or inp.get("new_source"))]
            pairs += [(e.get("old_string"), e.get("new_string")) for e in edits if isinstance(e, dict)]
            if any(gate(a) != gate(b) for a, b in pairs):
                return "config", path
        return None, path
    if tool.startswith("mcp__"):
        if tool.startswith(CHROME) or inp.get("action_summary") or inp.get("actions"):
            category, detail = classify_browser(inp, tool.split("__")[-1], profile)
            if category:
                return category, detail
        if GUESTS.search(json.dumps(inp)):
            return "send", "event with guests: " + str(inp.get("summary", ""))[:150]
        if profile and tool.split("__")[-1] == "create_filter" and "forward" in json.dumps(inp).casefold():
            return "send", "a mail filter that forwards messages"
        words = set(tool.split("__")[-1].split("_"))
        if words & MCP_PAY:
            return "payment", tool
        if words & MCP_SEND:
            return "send", tool
    return None, ""


# ---------------------------------------------------------------- family profiles

# A profile is another person using the same install (docs/profiles.md). Its bot runs claude inside its own folder
# and tells this hook, through environment variables, which folder that is and what else it may touch:
#   AGENT_PROFILE_DIR      the profile's folder, inside the vault (.agent/profiles/<name>)
#   AGENT_VAULT_DIR        the vault itself
#   AGENT_PROFILE_VAULT    none: only its own folder | read: the vault is readable | write: readable and editable
#   AGENT_PROFILE_ACTIONS  ask: send, purchase and payment ask on the profile's own chat | deny: never
#   AGENT_PROFILE_MCP      1: the owner's connected tools (mail, calendar, drive, browser) are on, anything else: off
#   AGENT_PROFILE_PRIVATE  more private folders, one per line (PROFILE_PRIVATE in .env): closed to profiles like .agent
# Whatever is missing or unclear means the strictest choice. Like the rest of this file it is a safety net: it reads
# paths in tool calls and shell commands, it does not stop a program from building a path some other way.
TMP_DIRS = ("/tmp", "/private/tmp", "/var/folders", "/private/var/folders")
PRIVATE_NAME = re.compile(r"(^\.env(?!\.example$)(\.[\w-]+)*$|\.local\.[\w.-]+$)", re.IGNORECASE)
READ_TOOLS = {"Read": "file_path", "Glob": "path", "Grep": "path"}
WRITE_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
MUTATORS = {"rm", "rmdir", "mv", "tee", "touch", "mkdir", "ln", "chmod", "chown", "truncate", "patch", "unlink"}
COPIERS = {"cp", "rsync", "install", "ditto"}  # the last path is written, the others are only read
LISTERS = {"ls", "cd", "pwd", "stat", "file", "echo", "printf"}  # name a folder without reading what is inside


def profile_from_env(env):
    """The profile rules for this call, or None when the call is not from a profile."""
    own = env.get("AGENT_PROFILE_DIR")
    if not own:
        return None
    vault = env.get("AGENT_VAULT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(own)))
    mode = env.get("AGENT_PROFILE_VAULT")
    return {"dir": os.path.realpath(own), "vault": os.path.realpath(vault),
            "mode": mode if mode in ("read", "write") else "none",
            "actions": "ask" if env.get("AGENT_PROFILE_ACTIONS") == "ask" else "deny",
            "mcp": env.get("AGENT_PROFILE_MCP") == "1",
            "browser": env.get("AGENT_PROFILE_BROWSER") == "1",
            "print": env.get("AGENT_PROFILE_PRINT") == "1",
            "desktop": env.get("AGENT_PROFILE_DESKTOP") == "1",
            "scripts": env.get("AGENT_PROFILE_SCRIPTS") == "1",
            "photos": os.path.realpath(os.path.expanduser(env["AGENT_PROFILE_PHOTOS"]))
                      if env.get("AGENT_PROFILE_PHOTOS") else "",
            "servers": [s for s in str(env.get("AGENT_PROFILE_SERVERS", "")).split("\n")
                        if re.match(r"^[a-z0-9]+(_[a-z0-9]+)*$", s) and not s.startswith("claude")],
            "readonly": [os.path.realpath(os.path.join(vault, os.path.expanduser(p.strip())))
                         for p in str(env.get("AGENT_PROFILE_READONLY", "")).split("\n") if p.strip()],
            "private": [os.path.realpath(os.path.join(vault, os.path.expanduser(p.strip())))
                        for p in str(env.get("AGENT_PROFILE_PRIVATE", "")).split("\n") if p.strip()]}


def private_zones(prof):
    v = prof["vault"]
    return [os.path.join(v, ".agent"), os.path.join(v, "soul.md"), os.path.join(v, ".git"),
            os.path.join(v, "00_inbox", "telegram")] + prof.get("private", [])


def inside(path, folder):
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def profile_path(path, cwd, prof, write=False, lister=False):
    """Why this profile may not use the path, or None if it may."""
    if not isinstance(path, str) or not path or "\x00" in path:
        return None
    p = os.path.realpath(expand(path, cwd))
    own, vault = prof["dir"], prof["vault"]
    if inside(p, own):
        return None
    home = os.path.realpath(os.path.expanduser("~"))
    for zone in private_zones(prof):
        # macOS disks ignore case by default: .AGENT is .agent, so private zones are compared case-blind
        zone, pc = zone.casefold(), p.casefold()
        if inside(pc, zone):
            return "that is the owner's or another profile's private data"
        if not lister and zone.startswith(pc.rstrip(os.sep) + os.sep):
            return "that folder contains private data, name a folder inside your own folder or the shared notes"
    if PRIVATE_NAME.search(os.path.basename(p)):
        return "secrets and *.local files are for the owner only"
    if inside(p, vault):
        if prof["mode"] == "none":
            return "this profile may only use its own folder"
        if write and prof["mode"] != "write":
            return "this profile may read the shared notes but not change them"
        # The owner's instructions: whoever writes them decides what the owner's assistant does. Case-blind, like above.
        if write:
            rel = os.path.relpath(p, vault).casefold().split(os.sep)
            if INSTRUCTIONS.match(rel[-1]) or any(r.startswith(".") for r in rel):
                return "the instructions of the owner's assistant and hidden folders are read-only for a profile"
            for r in [x.casefold() for x in prof.get("readonly", [])]:
                if inside(p.casefold(), r) or r.startswith(p.casefold().rstrip(os.sep) + os.sep):
                    return "the owner keeps that note or folder read-only for profiles"
        return None
    if any(inside(p, t) for t in TMP_DIRS) or p == "/dev/null":
        return None
    # PROFILE_PHOTOS: the picture files of the Photos library, read only (not its database or other folders)
    if prof.get("photos") and not write and any(
            inside(p, os.path.join(prof["photos"], *sub)) for sub in (("originals",), ("resources", "derivatives"))):
        return None
    if inside(p, home) or p == home:
        return "that is outside the vault, in the home folder"
    return None if not write else "writes outside the vault are not allowed for a profile"


# Programs that run code: a profile could open any file by name from inside them, where the guard cannot see the
# path. Only the bot's memory search is allowed (it runs in the profile's own folder): the memory.py of this very
# install, run by python3 with no option but -I or -B, and no PYTHON* variable anywhere on the line.
INSTRUCTIONS = re.compile(r"^(claude|gemini|agents)(\.local)?\.md$|^soul.*\.md$|^\.mcp\.json$")
# The only tools a profile has, besides the mcp ones switched on for it
PROFILE_TOOLS = {"Read", "Edit", "Write", "MultiEdit", "NotebookEdit", "Glob", "Grep", "WebSearch", "WebFetch",
                 "TodoWrite", "Bash", "BashOutput", "KillShell", "Agent", "Task", "ToolSearch",
                 # how a subagent gives its result back to the session that started it, and to nobody else (seen
                 # 2026-12-21: refused, so every search was written twice and its result lost)
                 "SubagentHandback"}
INTERPRETERS = re.compile(r"^(python[\d.]*|perl|ruby|node|osascript|php|swift|lua|tclsh|awk|gawk|jq)$")
INDIRECT = re.compile(r"\$|[*?\[]")  # a variable or a wildcard can spell a path the guard does not see
MEMORY = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bot", "memory.py"))
USAGE = os.path.join(os.path.dirname(MEMORY), "usage.py")
BROWSER = os.path.join(os.path.dirname(MEMORY), "browser.py")  # opens and closes Chrome for a browser task
PRINTER = os.path.join(os.path.dirname(MEMORY), "printer.py")  # prints one PDF or image of the profile's own folder
DESKTOP = os.path.join(os.path.dirname(MEMORY), "desktop.py")  # copies one file of the profile to the desktop
SANDBOX = os.path.join(os.path.dirname(MEMORY), "sandbox.py")  # runs one script of the profile, closed in by the system
SAY = os.path.join(os.path.dirname(MEMORY), "say.py")  # one short progress line to the person's own chat
PYTHON_CMD = re.compile(r"^(/usr/bin/)?python3(\.\d+)?$")


def is_python(word):
    """python3 on PATH, the system one, or the very interpreter that runs this hook (on Windows there is no
    python3: the bot and the prompt use the full path of its python.exe)."""
    norm = lambda p: os.path.normcase(os.path.normpath(p.replace("\\", "/")))
    return bool(PYTHON_CMD.match(word)) or bool(sys.executable) and norm(word) == norm(sys.executable)
STAY_PUT = {"cd", "pushd", "popd", "ls", "pwd"}  # all a profile may run in a folder that holds private data
GLOB_WORDS = {"[", "[[", "{", "{}"}  # the test command, a group, find's placeholder: not expanded by the shell


def memory_search(words, cwds, others):
    """True when the words run this install's memory search, and nothing else."""
    if not is_python(words[0]) or any("PYTHON" in w for w in others):
        return False
    args = words[1:]
    while args and args[0] in ("-I", "-B"):
        args = args[1:]
    return (len(args) >= 2 and args[1] in ("search", "index")
            and all(os.path.realpath(expand(args[0], c)) == MEMORY for c in cwds))


def browser_script(words, cwds, others):
    """True when the words run this install's browser.py open, close, status or front, and nothing else."""
    if not is_python(words[0]) or any("PYTHON" in w for w in others):
        return False
    args = words[1:]
    while args and args[0] in ("-I", "-B"):
        args = args[1:]
    return (len(args) == 2 and args[1] in ("open", "close", "status", "front")
            and all(os.path.realpath(expand(args[0], c)) == BROWSER for c in cwds))


def printer_script(words, cwds, others):
    """True when the words run this install's printer.py with one plain path, and nothing else. The script itself
    refuses anything but a PDF or an image inside the profile's folder, which it reads from AGENT_PROFILE_DIR: so no
    other command of the line may name an AGENT_ variable (unset, env -u, a new value)."""
    if not words or not is_python(words[0]) or any("PYTHON" in w or "AGENT_" in w for w in others):
        return False
    args = words[1:]
    while args and args[0] in ("-I", "-B"):
        args = args[1:]
    return (len(args) == 2 and "$" not in args[1] and "`" not in args[1] and not args[1].startswith("-")
            and all(os.path.realpath(expand(args[0], c)) == PRINTER for c in cwds))


def desktop_script(words, cwds, others):
    """True when the words run this install's desktop.py with one plain path, and nothing else: as for the printer,
    the script itself limits what is copied, from AGENT_PROFILE_DIR."""
    if not words or not is_python(words[0]) or any("PYTHON" in w or "AGENT_" in w for w in others):
        return False
    args = words[1:]
    while args and args[0] in ("-I", "-B"):
        args = args[1:]
    return (len(args) == 2 and "$" not in args[1] and "`" not in args[1] and not args[1].startswith("-")
            and all(os.path.realpath(expand(args[0], c)) == DESKTOP for c in cwds))


def sandbox_script(words, cwds, others):
    """True when the words run this install's sandbox.py with a script and plain arguments, and nothing else. The
    system limits what the script reaches, from AGENT_PROFILE_DIR: so, as for the printer, no other command of the
    line may name an AGENT_ variable."""
    if not words or not is_python(words[0]) or any("PYTHON" in w or "AGENT_" in w for w in others):
        return False
    args = words[1:]
    while args and args[0] in ("-I", "-B"):
        args = args[1:]
    return (len(args) >= 2 and not any("$" in a or "`" in a for a in args) and args[1].endswith(".py")
            and all(os.path.realpath(expand(args[0], c)) == SANDBOX for c in cwds))


def say_script(words, cwds, others):
    """True when the words run this install's say.py with one plain text (no $, so no variable is spelled out into
    the chat), and nothing else. It writes only to the chat that started this session, so it is never asked about."""
    if not words or not is_python(words[0]) or any("PYTHON" in w for w in others):
        return False
    args = words[1:]
    while args and args[0] in ("-I", "-B"):
        args = args[1:]
    return (len(args) == 2 and "$" not in args[1] and "`" not in args[1]
            and all(os.path.realpath(expand(args[0], c)) == SAY for c in cwds))


def unquoted_glob(command):
    """True when a word has *, ?, [ or { outside quotes: the shell turns it into names the guard never sees."""
    quote, word, globby, i = None, "", False, 0
    while i <= len(command):
        ch = command[i] if i < len(command) else " "
        i += 1
        if quote:
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"':
                i += 1
            word += "x"
            continue
        if ch in "'\"":
            quote, word = ch, word + "x"
        elif ch == "\\":
            word, i = word + "x", i + 1
        elif ch == "#" and not word:
            while i < len(command) and command[i] != "\n":
                i += 1
        elif ch.isspace() or ch in ";&|()<>":
            if globby and word not in GLOB_WORDS:
                return True
            word, globby = "", False
        else:
            word += ch
            globby = globby or ch in "*?[{"
    return False


def profile_bash(command, cwd, prof):
    """Reason for a shell command a profile may not run, or None."""
    command, bodies = split_heredocs(command)
    commands, targets = parse(command)
    # "cd x && cat y" reads x/y: every path is checked from every folder the line may have moved to
    cwds = [cwd]
    for words in commands:
        if words and os.path.basename(words[0]) in ("cd", "pushd"):
            dest = next((a for a in words[1:] if not a.startswith("-")), "~")
            cwds += [os.path.realpath(expand(dest, c)) for c in list(cwds)]
    if unquoted_glob(command):
        return "a profile names files plainly: no wildcards or braces outside quotes"
    # a folder that holds private data (the vault, the home) may be named but not searched: grep -r and rg with no
    # path would read all of it
    closed = any(not inside(c, prof["dir"]) and (inside(c.casefold(), z.casefold())
                                                 or z.casefold().startswith(c.casefold().rstrip(os.sep) + os.sep))
                 for c in cwds for z in private_zones(prof))
    parts = [a or b for a, b in SUBSHELL.findall(command)] + bodies
    for part in parts:
        found = next(filter(None, (profile_bash(part, c, prof) for c in cwds)), None)
        if found:
            return found

    def check(value, write=False, lister=False):
        return next(filter(None, (profile_path(value, c, prof, write=write, lister=lister) for c in cwds)), None)

    for t in targets:
        why = check(t, write=True)
        if why:
            return why
    for line in commands:
        words = line
        while words and (ASSIGNMENT.match(words[0]) or os.path.basename(words[0]) in WRAPPERS):
            words = words[1:]
            while words and WRAPPER_ARG.match(words[0]):
                words = words[1:]
        if not words:
            continue
        if len(words) < len(line) and any(INTERPRETERS.match(os.path.basename(w)) or is_python(w)
                                          or os.path.basename(w) in SHELLS for w in words[1:]):
            # a wrapper option with a value ("env -u X python3 ...") hides the real command behind that value
            return "a profile does not run scripts or inline code: they can open files the guard cannot check"
        name, args = os.path.basename(words[0]), words[1:]
        # what could set a PYTHON* variable for the memory search: its own prefix and the other commands
        others = line[:len(line) - len(words)] + [w for c in commands if c is not line for w in c]
        if closed and words[0] not in STAY_PUT:
            return "that folder contains private data: there only ls and pwd, cd into a folder of shared notes first"
        if name == "git":
            return "git shows the history of every note in the vault, so profiles do not use it"
        if name in SHELLS:
            for i, a in enumerate(args[:-1]):
                if re.match(r"^-[a-zA-Z]*c[a-zA-Z]*$", a):
                    found = next(filter(None, (profile_bash(args[i + 1], c, prof) for c in cwds)), None)
                    if found:
                        return found
        if memory_search(words, cwds, others) or say_script(words, cwds, others) or (
                prof.get("browser") and browser_script(words, cwds, others)) or (
                prof.get("print") and printer_script(words, cwds, others)) or (
                prof.get("desktop") and desktop_script(words, cwds, others)) or (
                prof.get("scripts") and sandbox_script(words, cwds, others)):
            continue  # the memory search runs in the profile's own folder, so it only finds the profile's notes
        if INTERPRETERS.match(name) or (name in SHELLS and not any(re.match(r"^-[a-zA-Z]*c", a) for a in args)
                                        and any(not a.startswith("-") for a in args)):
            return "a profile does not run scripts or inline code: they can open files the guard cannot check"
        if any(INDIRECT.search(a) and ("/" in a or a.startswith(".") or "$" in a) for a in args):
            return "a profile names paths plainly, without variables or wildcards"
        in_place = name in ("sed", "perl") and any(re.match(r"^-[a-zA-Z]*i", a) for a in args)
        paths = [a for a in args if not (a.startswith("-") and "=" not in a)]
        for n, a in enumerate(paths):
            value = a.split("=", 1)[1] if a.startswith("-") else a
            write = name in MUTATORS or in_place or (name in COPIERS and n == len(paths) - 1)
            why = check(value, write=write, lister=name in LISTERS)
            if why:
                return why
    return None


def profile_powershell(command, cwd, prof):
    """Reason for a PowerShell command a profile may not run, or None. PowerShell can reach any file in too many
    ways for the path checks of profile_bash, so a profile runs only its memory search (and the browser helper when
    the browser is on for it) there. Everything else goes through the Bash tool or the file tools."""
    why = "in PowerShell a profile only runs its memory search: use the file tools or the Bash tool"
    if not isinstance(command, str) or re.search(r"[$`;|<>{}()\[\]]|@'|@\"", command.replace("\\", "/")):
        return why
    try:
        commands, targets = parse(ps_text(command))
    except ValueError:
        return why
    if len(commands) != 1 or targets:
        return why
    words = commands[0]
    if memory_search(words, [cwd], []) or say_script(words, [cwd], []) or (
            prof.get("browser") and browser_script(words, [cwd], [])):
        return None
    return why


def classify_profile(tool, inp, cwd, prof):
    """Return (category, reason) for a call from a profile. Category is None when the profile rules allow it."""
    inp = inp if isinstance(inp, dict) else {}
    if tool.startswith("mcp__"):
        own = next((s for s in prof["servers"] if tool.startswith(f"mcp__{s}__")), None)
        chrome = tool.startswith(CHROME)
        if not (prof["mcp"] or own or (chrome and prof["browser"])):
            return "profile", "the owner's mail, calendar, drive and browser are off for profiles (PROFILE_MCP=1 turns them on)"
        text = json.dumps(inp, ensure_ascii=False).casefold()
        if chrome and not prof["mcp"] and "mail.google." in text:
            return "profile", "the owner's mail stays the owner's, in the browser too"
        if own and tool.split("__")[-1] in ("delete_email", "batch_delete_emails"):
            return "profile", "deleting for ever is off: move it to the trash instead"
        if own or (chrome and tool.endswith("file_upload")):  # files that leave the machine or are written on it
            for key, value in inp.items():
                if key.casefold() in ("paths", "path", "file_path", "attachments", "savepath", "filename"):
                    for v in (value if isinstance(value, list) else [value]):
                        why = profile_path(v, cwd, prof, write=key.casefold() in ("savepath",))
                        if why:
                            return "profile", why
        return None, ""
    if tool == "PowerShell":
        return ("profile", why) if (why := profile_powershell(inp.get("command"), cwd, prof)) else (None, "")
    if tool not in PROFILE_TOOLS:
        return "profile", "that tool is not available to profiles"
    if tool == "Bash":
        return ("profile", why) if (why := profile_bash(str(inp.get("command", "")), cwd, prof)) else (None, "")
    key = WRITE_TOOLS.get(tool) or READ_TOOLS.get(tool)
    if key:
        target = inp.get(key) or (cwd if tool in ("Glob", "Grep") else "")
        why = profile_path(str(target), cwd, prof, write=tool in WRITE_TOOLS)
        if not why and tool == "Glob":
            pattern = str(inp.get("pattern", ""))
            if pattern.startswith(("/", "~")) or ".." in pattern.split("/"):
                why = profile_path(pattern.split("*")[0] or "/", cwd, prof)
        return ("profile", why) if why else (None, "")
    return None, ""


# ---------------------------------------------------------------- asking the owner

def telegram_send(token, chat, text, keyboard):
    body = json.dumps({"chat_id": chat, "text": text, "reply_markup": keyboard}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=15).read()


ASK_WORDS = {  # question and buttons in the language chosen at setup (AGENT_LANGUAGE, passed by the bot)
    "it": {"q": "Confermi?", "yes": "Sì", "no": "No",
           "send": "invio", "purchase": "acquisto", "payment": "pagamento"},
    "en": {"q": "Confirm?", "yes": "Yes", "no": "No",
           "send": "sending", "purchase": "purchase", "payment": "payment"},
}


def write_atomic(path, text):
    """Write a small file so that a reader sees either nothing or the whole content, never half of it."""
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def expired_mark(folder, env):
    """approvals/<turn>.expired: a question of this background job ran out of time, and the bot offers a button to take
    the job up again. None outside a job: in the chat the person just writes."""
    turn = str(env.get("AGENT_TURN", ""))
    return os.path.join(folder, turn + ".expired") if env.get("AGENT_JOB") == "1" and turn.isalnum() else None


def drop_older_mark(mark, start):
    """The person answered a question asked after the expired one: the job has its answer, nothing to offer."""
    try:
        with open(mark) as f:
            if float(f.read()) <= start:
                os.remove(mark)
    except (OSError, TypeError, ValueError):
        pass


def ask_owner(category, detail, env, timeout=WAIT):
    """Send Yes/No buttons and wait for the bot to write the answer file. Anything but a clear yes is a no.

    Each question has its own files: approvals/<id>.pending (written by this hook, read by the bot) and
    approvals/<id>.answer ("ok" or "no", written by the bot with a rename). Two hooks waiting at the same time
    (chat and a background job, or two calls of one job) never read or remove each other's files."""
    folder = os.path.join(env["AGENT_STATE_DIR"], "approvals")
    os.makedirs(folder, exist_ok=True)
    aid = uuid.uuid4().hex[:8]
    pending = os.path.join(folder, aid + ".pending")
    answer = os.path.join(folder, aid + ".answer")
    mark = expired_mark(folder, env)
    words = ASK_WORDS["it" if str(env.get("AGENT_LANGUAGE", "")).lower().startswith("it") else "en"]
    start = time.time()
    try:
        write_atomic(pending, json.dumps({"id": aid, "t": int(start), "pid": os.getpid()}))
        keyboard = {"inline_keyboard": [[{"text": words["yes"], "callback_data": f"ok:{aid}"},
                                         {"text": words["no"], "callback_data": f"no:{aid}"}]]}
        what = words.get(category, category)
        telegram_send(env["TELEGRAM_BOT_TOKEN"], env["TELEGRAM_CHAT_ID"],
                      f"{words['q']} ({what})\n{detail}"[:900], keyboard)
        while time.time() - start < timeout:
            if os.path.exists(answer):
                with open(answer) as f:
                    verdict = f.read().strip()
                if mark and verdict in ("ok", "no"):
                    drop_older_mark(mark, start)
                if verdict == "ok":
                    return "allow", "approved by the owner"
                if verdict == "no":
                    return "deny", "the owner said no"
            time.sleep(1)
        if mark:
            write_atomic(mark, str(time.time()))
            return "deny", ("no answer from the owner in time. Do not ask again in this run: write in the progress note "
                            "exactly where you are, then end with a short reply saying what is ready and what waits for "
                            "them. They get a button to take this job up again when they are back")
        return "deny", "no answer from the owner in time"
    except Exception as exc:  # network down, bad token, full disk: never allow by accident
        return "deny", f"could not ask the owner: {exc}"
    finally:
        for p in (pending, answer):
            try:
                os.remove(p)
            except OSError:
                pass


def off_limits(inp, env):
    """True when the call names a folder listed in OFF_LIMITS, written out, with ~ or with $HOME."""
    text = json.dumps(inp, ensure_ascii=False).replace("\\/", "/")
    home = os.path.expanduser("~")
    for p in filter(None, str(env.get("AGENT_OFF_LIMITS", "")).split("\n")):
        forms = {p} | ({"~" + p[len(home):], "$HOME" + p[len(home):], "${HOME}" + p[len(home):]}
                       if p.startswith(home + "/") else set())
        if any(f in text for f in forms):
            return True
    return False


def extra_rules(path, tool, inp, cwd, profile):
    """The owner's own rules (EXTRA_RULES in .env): a module with decide(tool, inp, cwd, profile_name) returning
    (None | "deny" | "send" | "purchase" | "payment", reason). They only add refusals and questions; anything they
    cannot answer, a missing file included, is a refusal."""
    import importlib.util
    if not os.path.isfile(path):
        raise RuntimeError(f"EXTRA_RULES not found: {path}")
    spec = importlib.util.spec_from_file_location("agent_extra_rules", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    name = os.path.basename(profile["dir"].rstrip("/")) if profile else None
    found = mod.decide(tool, inp if isinstance(inp, dict) else {}, cwd, name)
    kind, why = found if isinstance(found, tuple) and len(found) == 2 else ("deny", "unreadable answer")
    if kind is not None and kind != "deny" and kind not in ASK:
        return "deny", f"unknown answer {kind!r}"
    return kind, str(why or "")


def decide(event, env):
    """Return (decision, reason) for one PreToolUse event: allow, deny or ask (let Claude Code prompt)."""
    if not isinstance(event, dict) or not isinstance(event.get("tool_name"), str):
        return "deny", "unreadable hook input"
    if off_limits(event.get("tool_input"), env):
        return "deny", "that folder is off limits for the assistant (OFF_LIMITS in .env)"
    PROTECTED[:] = [p.strip() for p in str(env.get("AGENT_PROTECTED", "")).split("\n") if p.strip()]
    extra = str(env.get("AGENT_EXTRA_RULES") or "").strip()
    if extra:  # the owner's own rules are protected like the guard itself
        PROTECTED.extend({extra, os.path.realpath(extra)})
    try:
        profile = profile_from_env(env)
        cwd = event.get("cwd") or os.getcwd()
        category, detail = classify(event["tool_name"], event.get("tool_input"), cwd, profile)
        if extra and (category is None or category in ASK):
            more, why = extra_rules(extra, event["tool_name"], event.get("tool_input"), cwd, profile)
            if more == "deny":
                return "deny", f"not allowed by the owner's rules: {why}"
            if more in ASK and category is None:
                category, detail = more, why
    except Exception as exc:
        return "deny", f"guard error: {exc}"
    if category is None:
        return "allow", ""
    if category == "profile":
        return "deny", f"not allowed for this profile: {detail}"
    if category in DENY_REASONS:
        return "deny", DENY_REASONS[category]
    if profile and profile["actions"] != "ask":
        return "deny", "this profile cannot send, buy or pay (PROFILE_ACTIONS=ask in its .env file turns on Yes/No)"
    if all(env.get(k) for k in ("AGENT_STATE_DIR", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")):
        return ask_owner(category, detail, env)
    return "ask", f"{category}: needs the owner's confirmation"


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = None
    decision, reason = decide(event, dict(os.environ))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
