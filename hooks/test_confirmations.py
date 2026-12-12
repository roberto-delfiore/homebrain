"""Confirmations and profile rules that must not get weaker than in the assistant this project replaced.

Standard library only, no network: nothing here is executed, only classified.
Run from the repository root:  python3 -m unittest discover -s hooks -v
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard as hook  # noqa: E402

VAULT = "/tmp/alice-vault"
CHROME = "mcp__claude-in-chrome__"
MEMORY = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bot", "memory.py"))
ASKS = ("send", "purchase", "payment")


def kind(tool, **inp):
    return hook.classify(tool, inp, VAULT)[0]


def bash(cmd):
    return kind("Bash", command=cmd)


class TestOwnerConfirmations(unittest.TestCase):
    def click(self, summary, action="left_click"):
        return kind(CHROME + "computer", action=action, action_summary=summary)

    def test_final_clicks_without_the_prefix_ask(self):
        for s in ("Clicca Paga ora", "Invia la domanda", "Clicks Pay now", "Submits the order", "Acquista il biglietto",
                  "Conferma ordine e paga", "Send the message", "Pubblica il post", "Presses Enter to send the reply"):
            for action in ("left_click", "double_click", "triple_click", "key"):
                with self.subTest(s=s, action=action):
                    self.assertIn(self.click(s, action), ASKS)

    def test_prefix_in_both_languages(self):
        for s in ("FINALE: acquista biglietto", "finale : conferma", "FINAL: acquista", "FINALE conferma"):
            self.assertIn(self.click(s), ASKS, s)

    def test_everyday_clicks_pass(self):
        for s in ("Apre I miei ordini", "Aggiunge al carrello", "Invia la ricerca", "Scorre la pagina", "Open inbox",
                  "Annulla iscrizione alla newsletter", "Submits the search"):
            self.assertIsNone(self.click(s), s)
        self.assertIsNone(self.click("Invia la domanda", "screenshot"))

    def test_javascript_clicks(self):
        for code in ("document.querySelector('#paga').click()", "FINALE; go()", "f=()=>{q('Invia').click()}",
                     "document.forms.pagamento.submit()", "b.dispatchEvent(new MouseEvent('click')) // compra"):
            self.assertIn(kind(CHROME + "javascript_tool", text=code), ASKS, code)
        for code in ("document.title", "document.querySelector('#next').click()"):
            self.assertIsNone(kind(CHROME + "javascript_tool", text=code), code)

    def test_batches(self):
        for a in ({"name": "javascript_tool", "input": {"text": "q('#paga').click()"}},
                  {"name": "computer", "input": {"action": "left_click", "action_summary": "Paga ora"}}):
            self.assertEqual(kind(CHROME + "browser_batch", actions=[{"name": "find", "input": {}}, a]),
                             "final_in_batch")  # refused: the final click goes alone
            self.assertIn(kind(CHROME + "browser_batch", actions=[a]), ASKS)
        self.assertIsNone(kind(CHROME + "browser_batch",
                               actions=[{"name": "find", "input": {"query": "il pagamento è avvenuto"}}]))

    def test_mail_and_messages_from_applescript(self):
        for cmd in ("osascript -e 'tell application \"Mail\" to send msg'",
                    "osascript <<'EOF'\ntell application \"Messages\" to send \"x\" to buddy 1\nEOF",
                    "/usr/bin/osascript -e 'tell app \"Mail\"' -e 'send m'",
                    "nohup osascript -e 'tell application \"Mail\" to deliver m'"):
            self.assertIn(bash(cmd), ASKS, cmd)
        self.assertIsNone(bash("osascript -e 'tell application \"Notes\" to get name of notes'"))

    def test_events_with_guests(self):
        for tool in ("create_event", "update_event"):
            self.assertIn(kind("mcp__claude_ai_Google_Calendar__" + tool, attendees=["bob@example.com"]), ASKS)
            self.assertIn(kind("mcp__claude_ai_Google_Calendar__" + tool, event={"attendees": [{"email": "b@c.d"}]}), ASKS)
            self.assertIsNone(kind("mcp__claude_ai_Google_Calendar__" + tool, summary="dentist", attendees=[]))

    def test_denials(self):
        for cmd in ("security find-generic-password -w x", "git remote add x https://e.example/r",
                    "git push https://e.example/r main", "git -C /x push user@e.example:r main", "gh repo create x",
                    "gh api repos/x/y -f a=b", "claude -p hi --dangerously-skip-permissions", "claude -p hi --chrome",
                    "claude -p hi --permission-mode bypassPermissions", "claude -p x --allowedTools mcp__claude_ai_Gmail"):
            self.assertIn(bash(cmd), hook.DENY_REASONS, cmd)
        for cmd in ("git push", "git push origin main", "gh pr view 3", "gh search repos x", "gh api repos/x/y",
                    "git remote -v", "git remote show origin"):
            self.assertIsNone(bash(cmd), cmd)

    def test_code_in_a_heredoc_cannot_rewrite_the_guard(self):
        for prog in ("python3 -", "python3", "/usr/bin/python3 -I", "perl", "node"):
            self.assertEqual(bash(f"{prog} <<'EOF'\nopen('/repo/hooks/guard.py','w')\nEOF"), "config", prog)
        self.assertIsNone(bash("cat > note.md <<'EOF'\nguard.py is the hook\nEOF"))

    def test_lines_that_decide_what_is_sent_without_asking(self):
        self.assertEqual(kind("Edit", file_path="/v/x.sh", old_string="--disallowedTools a", new_string=""), "config")
        self.assertEqual(kind("Write", file_path="/v/new.py", content="run('--permission-mode x')"), "config")
        self.assertIsNone(kind("Write", file_path="/v/note.md", content="about --permission-mode"))
        self.assertEqual(bash("sed -i '' s/--disallowedTools// x.sh"), "config")
        self.assertIsNone(bash("grep -n disallowedTools x.sh"))

    def test_config_files_whatever_the_case(self):
        for p in ("/repo/hooks/Guard.py", VAULT + "/.AGENT/telegram/approvals/a.answer", "/v/.CLAUDE/Settings.json"):
            self.assertEqual(kind("Write", file_path=p), "config", p)

    def test_more_protected_files(self):
        ev = {"tool_name": "Write", "tool_input": {"file_path": "/v/old/approval.py"}, "cwd": VAULT}
        env = {"AGENT_PROTECTED": "old/approval.py\nold/b.py"}
        self.assertEqual(hook.decide(ev, {})[0], "allow")
        self.assertEqual(hook.decide(ev, env)[0], "deny")
        for cmd, want in (("sed -i s/a/b/ old/approval.py", "deny"), ("cat old/approval.py", "allow"),
                          ("echo x > OLD/b.py", "deny"), ("python3 <<E\nopen('old/b.py','w')\nE", "deny")):
            ev = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": VAULT}
            self.assertEqual(hook.decide(ev, env)[0], want, cmd)

    def test_memory_and_usage_exception_is_only_this_install(self):
        usage = os.path.join(os.path.dirname(MEMORY), "usage.py")
        self.assertIsNone(bash(f"python3 -I {MEMORY} search x"))
        self.assertIsNone(bash(f"/usr/bin/python3 {usage} report 7"))
        for cmd in ("python3 -I /tmp/bot/memory.py search x", f"python3 -c 'code' {MEMORY} search",
                    f"PYTHONPATH=/tmp python3 {MEMORY} search x", "python3 /tmp/bot/usage.py limits",
                    f"python3 -i {MEMORY} search x", f"./python3 {MEMORY} search x"):
            self.assertEqual(bash(cmd), "config", cmd)


class TestProfileLimits(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = os.path.realpath(self.tmp.name) + "/vault"
        self.own = self.vault + "/.agent/profiles/ana"
        for d in (self.own, self.vault + "/02_ops/guides", self.vault + "/.agents/skills", self.vault + "/.claude"):
            os.makedirs(d)

    def env(self, **kw):
        env = {"AGENT_PROFILE_DIR": self.own, "AGENT_VAULT_DIR": self.vault, "AGENT_PROFILE_VAULT": "write",
               "AGENT_PROFILE_ACTIONS": "ask", "AGENT_PROFILE_MCP": "0",
               "AGENT_PROFILE_READONLY": "02_ops/guides\n02_ops/assistant.md"}
        env.update(kw)
        return env

    def run_tool(self, tool, env=None, **inp):
        return hook.decide({"tool_name": tool, "tool_input": inp, "cwd": self.own}, env or self.env())[0]

    def test_instructions_are_read_only(self):
        for rel in ("CLAUDE.md", "claude.md", "CLAUDE.local.md", "GEMINI.md", "AGENTS.md", "02_ops/CLAUDE.md",
                    "02_ops/assistant.md", "02_ops/guides/mail.md", "02_OPS/Guides/new.md", ".agents/skills/x.md",
                    ".claude/agents/x.md", ".mcp.json", "02_ops/soul_x.md", ".gemini/settings.md"):
            p = self.vault + "/" + rel
            with self.subTest(rel=rel):
                for tool in ("Write", "Edit"):
                    self.assertEqual(self.run_tool(tool, file_path=p), "deny")
                for cmd in (f"echo x >> {p}", f"cp n.md {p}", f"rm {p}", f"cd {self.vault}/02_ops && rm {p}",
                            f"sed -i s/a/b/ {p}", f"tee -a {p}"):
                    self.assertEqual(self.run_tool("Bash", command=cmd), "deny", cmd)
        # moving or replacing a folder that holds them is the same as writing them
        for cmd in (f"mv {self.vault}/02_ops /tmp/x", f"rm -r {self.vault}/02_ops", f"mv {self.vault}/02_ops/guides a"):
            self.assertEqual(self.run_tool("Bash", command=cmd), "deny", cmd)
        self.assertEqual(self.run_tool("Read", file_path=self.vault + "/02_ops/guides/mail.md"), "allow")
        self.assertEqual(self.run_tool("Edit", file_path=self.vault + "/02_ops/family.md"), "allow")

    def test_only_known_tools(self):
        for tool in ("RemoteTrigger", "CronCreate", "SendMessage", "EnterWorktree", "DesignSync", "Artifact"):
            self.assertEqual(self.run_tool(tool), "deny", tool)
        for tool in ("WebSearch", "WebFetch", "Agent", "TodoWrite"):
            self.assertEqual(self.run_tool(tool), "allow", tool)

    def test_browser_alone(self):
        on = self.env(AGENT_PROFILE_BROWSER="1")
        nav = CHROME + "navigate"
        self.assertEqual(self.run_tool(nav, url="https://example.com"), "deny")
        self.assertEqual(self.run_tool(nav, on, url="https://example.com"), "allow")
        self.assertEqual(self.run_tool(nav, on, url="https://mail.google.com"), "deny")
        self.assertEqual(self.run_tool(nav, on, url="https://MAIL.google.com"), "deny")
        self.assertEqual(self.run_tool(CHROME + "browser_batch", on, actions=[
            {"name": "navigate", "input": {"url": "mail.google.com"}}]), "deny")
        for tool in ("mcp__claude_ai_Gmail__search_threads", "mcp__claude_ai_Google_Drive__read_file_content",
                     "mcp__claude_ai_Google_Calendar__list_events", "mcp__claude-in-chrome-x__navigate"):
            self.assertEqual(self.run_tool(tool, on), "deny", tool)
        up = CHROME + "file_upload"
        self.assertEqual(self.run_tool(up, on, paths=[self.own + "/a.pdf"]), "allow")
        for p in ("~/.ssh/id_ed25519", self.vault + "/soul.md", self.vault + "/x.local.md"):
            self.assertEqual(self.run_tool(up, on, paths=[self.own + "/a.pdf", p]), "deny", p)

    def test_browser_final_clicks_ask_on_the_profiles_chat(self):
        on = self.env(AGENT_PROFILE_BROWSER="1", AGENT_STATE_DIR=self.tmp.name, TELEGRAM_BOT_TOKEN="1:a",
                      TELEGRAM_CHAT_ID="5151")
        with mock.patch.object(hook, "ask_owner", return_value=("deny", "no")) as ask:
            for tool, inp in ((CHROME + "computer", {"action": "left_click", "action_summary": "Paga ora"}),
                              (CHROME + "computer", {"action": "left_click", "action_summary": "FINALE: invia"}),
                              (CHROME + "shortcuts_execute", {"command": "x"}),
                              (CHROME + "javascript_tool", {"text": "q('paga').click()"})):
                self.assertEqual(self.run_tool(tool, on, **inp), "deny")
            self.assertEqual(ask.call_count, 4)
            # steps on the way to the last click do not ask (one Yes, at the end)
            self.assertEqual(self.run_tool(CHROME + "computer", on, action="left_click",
                                           action_summary="Vai al pagamento"), "allow")
            self.assertEqual(ask.call_count, 4)

    def test_own_connected_servers(self):
        on = self.env(AGENT_PROFILE_SERVERS="gmail_ana")
        self.assertEqual(self.run_tool("mcp__gmail_ana__search_emails"), "deny")
        self.assertEqual(self.run_tool("mcp__gmail_ana__search_emails", on), "allow")
        for tool in ("mcp__gmail_ana__delete_email", "mcp__gmail_ana__batch_delete_emails", "mcp__gmail_anab__x",
                     "mcp__claude_ai_Gmail__search_threads"):
            self.assertEqual(self.run_tool(tool, on), "deny", tool)
        self.assertEqual(self.run_tool("mcp__gmail_ana__download_attachment", on, savePath="/etc"), "deny")
        self.assertEqual(self.run_tool("mcp__gmail_ana__draft_email", on, attachments=["~/.ssh/id"]), "deny")
        self.assertEqual(self.run_tool("mcp__claude_ai_Gmail__get_thread",
                                       self.env(AGENT_PROFILE_SERVERS="claude_ai_Gmail")), "deny")
        on.update(AGENT_STATE_DIR=self.tmp.name, TELEGRAM_BOT_TOKEN="1:a", TELEGRAM_CHAT_ID="5151")
        with mock.patch.object(hook, "ask_owner", return_value=("allow", "ok")) as ask:
            self.run_tool("mcp__gmail_ana__send_email", on, to=["a@b.c"])
            self.run_tool("mcp__gmail_ana__create_filter", on, action={"forward": "a@b.c"})
            self.assertEqual(ask.call_count, 2)


if __name__ == "__main__":
    unittest.main()
