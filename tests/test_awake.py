"""Tests for bot/awake.py: holding the computer awake while on power. No real system call: fakes only.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))
import awake  # noqa: E402


class FakeKernel:
    def __init__(self):
        self.ac, self.states = 1, []

    def GetSystemPowerStatus(self, ref):
        ref._obj.ac = self.ac
        return 1

    def SetThreadExecutionState(self, flags):
        self.states.append(flags)
        return 1


class FakeProc:
    def __init__(self, cmd):
        self.cmd, self.ended = cmd, False

    def terminate(self):
        self.ended = True


class TestAwake(unittest.TestCase):
    def test_windows_holds_on_power_and_releases_on_battery(self):
        k = FakeKernel()
        a = awake.Awake(platform="win32", kernel=k)
        self.assertTrue(a.tick())
        self.assertTrue(a.tick())  # still on power: nothing new
        self.assertEqual(k.states, [awake.ES_CONTINUOUS | awake.ES_SYSTEM_REQUIRED])
        k.ac = 0
        self.assertFalse(a.tick())
        self.assertEqual(k.states[-1], awake.ES_CONTINUOUS)
        k.ac = 255  # unknown, a desktop: held
        self.assertTrue(a.tick())

    def test_linux_uses_systemd_inhibit_while_mains_is_online(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(tmp + "/AC")
            open(tmp + "/AC/type", "w").write("Mains\n")
            open(tmp + "/AC/online", "w").write("1\n")
            procs = []
            a = awake.Awake(platform="linux", popen=lambda c: procs.append(FakeProc(c)) or procs[-1],
                            which=lambda n: "/usr/bin/" + n, power_dir=tmp, pid=42)
            self.assertTrue(a.tick())
            self.assertEqual(procs[0].cmd[:2], ["systemd-inhibit", "--what=idle:sleep"])
            self.assertIn("--pid=42", procs[0].cmd)
            open(tmp + "/AC/online", "w").write("0\n")
            self.assertFalse(a.tick())
            self.assertTrue(procs[0].ended)
        missing = awake.Awake(platform="linux", which=lambda n: None, power_dir="/nowhere")
        self.assertFalse(missing.tick())  # no systemd-inhibit: nothing held, nothing broken

    def test_macos_caffeinate_ends_with_the_bot(self):
        procs = []
        a = awake.Awake(platform="darwin", popen=lambda c: procs.append(c), which=lambda n: "/usr/bin/" + n, pid=7)
        a.tick()
        self.assertEqual(procs, [["caffeinate", "-s", "-w", "7"]])

    def test_off_starts_nothing(self):
        self.assertIsNone(awake.start(False))


if __name__ == "__main__":
    unittest.main()
