"""Tests for bot/sandbox.py. On macOS the scripts really run in the sandbox: what matters is what it refuses."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))
import sandbox  # noqa: E402

TRY = """
import os, socket, subprocess, sys
def tried(name, f):
    try:
        f()
        print(name + "=yes")
    except BaseException:
        print(name + "=no")
"""


class SandboxCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.realpath(self.tmp.name)
        self.own = os.path.join(self.root, "profiles", "ana")
        self.work = os.path.join(self.own, "models")
        os.makedirs(self.work)
        os.makedirs(self.own + "/.agent")
        for path in ("/note.txt", "/.agent/chat.jsonl", "/soul.md"):
            self.write(self.own + path, "x")
        self.write(self.root + "/owner.txt", "private")

    def write(self, path, text):
        with open(path, "w") as f:
            f.write(text)
        return path


class TestWhatMayRun(SandboxCase):
    def test_only_a_python_file_in_a_subfolder_of_the_profile(self):
        good = self.write(self.work + "/a.py", "")
        self.assertEqual(sandbox.check(good, self.own), (good, ""))
        for bad in (self.write(self.own + "/a.py", ""), self.write(self.root + "/a.py", ""), self.work + "/missing.py",
                    self.write(self.own + "/.agent/a.py", ""), self.write(self.work + "/a.sh", "")):
            self.assertEqual(sandbox.check(bad, self.own)[0], "", bad)
        os.symlink(self.root + "/a.py", self.work + "/link.py")
        self.assertEqual(sandbox.check(self.work + "/link.py", self.own)[0], "")
        self.assertEqual(sandbox.check(good, "")[0], "")

    def test_other_systems_run_nothing(self):
        good = self.write(self.work + "/a.py", "")
        with mock.patch.object(sandbox.sys, "platform", "linux"), mock.patch.object(sandbox.subprocess, "run") as run:
            code, text = sandbox.run(good, [], self.own)
        self.assertEqual(code, 1)
        self.assertIn("only on macOS", text)
        run.assert_not_called()


@unittest.skipUnless(sys.platform == "darwin" and os.path.exists(sandbox.SANDBOX), "macOS only")
class TestTheWalls(SandboxCase):
    def tries(self, **actions):
        body = "".join(f"tried({n!r}, lambda: {a})\n" for n, a in actions.items())
        code, out = sandbox.run(self.write(self.work + "/try.py", TRY + body), [], self.own)
        self.assertEqual(code, 0, out)
        return dict(l.split("=") for l in out.splitlines() if "=" in l)

    def test_it_reads_the_profile_and_writes_next_to_itself(self):
        got = self.tries(read=f"open({self.own + '/note.txt'!r}).read()", write="open('part.stl', 'w').write('x')",
                         folder="os.makedirs('parts')")
        self.assertEqual(set(got.values()), {"yes"}, got)
        self.assertTrue(os.path.exists(self.work + "/part.stl"))

    def test_everything_else_is_refused(self):
        got = self.tries(
            owner=f"open({self.root + '/owner.txt'!r}).read()", owner_list=f"os.listdir({self.root!r})",
            home=f"os.listdir({os.path.expanduser('~')!r})", chat=f"open({self.own + '/.agent/chat.jsonl'!r}).read()",
            note=f"open({self.own + '/note.txt'!r}, 'w')", soul=f"open({self.own + '/soul.md'!r}, 'w')",
            rules="open('CLAUDE.md', 'w')", hidden="open('.mcp.json', 'w')", tmp="open('/tmp/homebrain-try', 'w')",
            link=f"os.symlink({self.root + '/owner.txt'!r}, 'l')", hard=f"os.link({self.root + '/owner.txt'!r}, 'h')",
            net="socket.create_connection(('127.0.0.1', 9), 1)", udp="socket.socket(type=2).sendto(b'x', ('127.0.0.1', 9))",
            program="subprocess.run(['/usr/bin/true'], check=True)", fork="os.fork()")
        self.assertEqual(set(got.values()), {"no"}, got)

    def test_no_token_reaches_the_script_and_arguments_do(self):
        script = self.write(self.work + "/env.py", "import os, sys\nprint(sorted(os.environ), sys.argv[1:])")
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:x"}):
            code, out = sandbox.run(script, ["90"], self.own)
        self.assertEqual(code, 0, out)
        self.assertNotIn("TELEGRAM", out)
        self.assertIn("['90']", out)

    def test_an_error_or_an_endless_script_is_reported(self):
        code, out = sandbox.run(self.write(self.work + "/bad.py", "1/0"), [], self.own)
        self.assertNotEqual(code, 0)
        self.assertIn("ZeroDivisionError", out)
        with mock.patch.object(sandbox, "SECONDS", 1):
            code, out = sandbox.run(self.write(self.work + "/loop.py", "import time\ntime.sleep(30)"), [], self.own)
        self.assertEqual(code, 1)
        self.assertIn("stopped", out)


if __name__ == "__main__":
    unittest.main()
