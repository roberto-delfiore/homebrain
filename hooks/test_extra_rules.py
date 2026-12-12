"""EXTRA_RULES: the owner's own rules on top of the guard (a module with decide(tool, inp, cwd, profile)).

They can only add refusals and Yes/No questions, never allow what the guard refuses. Nothing is executed.
Run from the repository root:  python3 -m unittest discover -s hooks -v
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard as hook  # noqa: E402

RULES = '''
def decide(tool, inp, cwd, profile):
    cmd = str(inp.get("command", ""))
    if "forbidden-word" in cmd:
        return "deny", "the owner's own rule"
    if "please-ask" in cmd:
        return "send", "the owner's own question"
    if "who-am-i" in cmd:
        return "deny", "profile=" + str(profile)
    if "boom" in cmd:
        raise RuntimeError("broken rules")
    return None, ""
'''


class TestExtraRules(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.rules = os.path.join(self.dir, "my_rules.py")
        with open(self.rules, "w") as f:
            f.write(RULES)
        self.env = {"AGENT_EXTRA_RULES": self.rules}

    def decide(self, cmd, env=None, tool="Bash"):
        inp = {"command": cmd} if tool == "Bash" else cmd
        return hook.decide({"tool_name": tool, "tool_input": inp, "cwd": "/tmp/alice-vault"}, self.env if env is None else env)

    def test_extra_refusal_wins(self):
        self.assertEqual(self.decide("echo forbidden-word")[0], "deny")
        self.assertIn("own rule", self.decide("echo forbidden-word")[1])

    def test_extra_question_asks(self):
        # no Telegram in the test env: "ask" means the guard would ask for a Yes
        self.assertEqual(self.decide("echo please-ask")[0], "ask")

    def test_harmless_still_allowed(self):
        self.assertEqual(self.decide("ls"), ("allow", ""))

    def test_cannot_allow_what_the_guard_refuses(self):
        self.assertEqual(self.decide("sudo rm -rf /")[0], "deny")

    def test_broken_rules_fail_closed(self):
        self.assertEqual(self.decide("echo boom")[0], "deny")
        with open(self.rules, "w") as f:
            f.write("this is not python(")
        self.assertEqual(self.decide("ls")[0], "deny")
        self.assertEqual(self.decide("ls", {"AGENT_EXTRA_RULES": self.dir + "/missing.py"})[0], "deny")

    def test_profile_name_reaches_the_rules(self):
        vault = self.dir
        env = dict(self.env, AGENT_PROFILE_DIR=vault + "/.agent/profiles/bea", AGENT_VAULT_DIR=vault,
                   AGENT_PROFILE_VAULT="read", AGENT_PROFILE_ACTIONS="ask")
        os.makedirs(env["AGENT_PROFILE_DIR"])
        reason = hook.decide({"tool_name": "Bash", "tool_input": {"command": "echo who-am-i"},
                              "cwd": env["AGENT_PROFILE_DIR"]}, env)[1]
        self.assertIn("profile=bea", reason)
        self.assertIn("profile=None", self.decide("echo who-am-i")[1])

    def test_rules_file_is_protected(self):
        for tool, inp in (("Write", {"file_path": self.rules, "content": "def decide(*a): return None, ''"}),
                          ("Edit", {"file_path": self.rules, "old_string": "deny", "new_string": "ok"})):
            self.assertEqual(self.decide(inp, tool=tool)[0], "deny")
        self.assertEqual(self.decide("rm " + self.rules)[0], "deny")

    def test_without_the_setting_nothing_changes(self):
        self.assertEqual(self.decide("echo forbidden-word", env={})[0], "allow")


if __name__ == "__main__":
    unittest.main()
