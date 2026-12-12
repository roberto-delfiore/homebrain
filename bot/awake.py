# Keeps the computer awake while the bot runs and the computer is on power. Standard library only.
#
# Changes no setting and needs no admin rights: it only holds the system awake while this process lives.
#   Windows  SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) from one thread, checked against
#            GetSystemPowerStatus every few minutes and released on battery. "Sleep: never" alone is not enough
#            on Modern Standby laptops.
#   Linux    systemd-inhibit --what=idle:sleep while on power (when systemd-inhibit exists)
#   macOS    caffeinate -s -w <pid>: macOS itself honours it only on power, and it ends with the bot
# A closed lid or the power button still put the computer to sleep. KEEP_AWAKE=off in .env turns this off.
import glob, os, shutil, subprocess, sys, threading, time

ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
CHECK_EVERY = 300  # seconds between two looks at the power source


class Awake:
    def __init__(self, platform=None, kernel=None, popen=subprocess.Popen, which=shutil.which,
                 power_dir="/sys/class/power_supply", pid=None):
        self.platform, self.kernel, self.popen, self.which = platform or sys.platform, kernel, popen, which
        self.power_dir, self.pid, self.held, self.proc = power_dir, pid or os.getpid(), False, None

    def _kernel(self):
        if self.kernel is None:
            import ctypes
            self.kernel = ctypes.windll.kernel32
        return self.kernel

    def on_ac(self):
        if self.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                            ("saver", ctypes.c_ubyte), ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]
            s = Status()
            if not self._kernel().GetSystemPowerStatus(ctypes.byref(s)):
                return True
            return s.ac != 0  # 1 on power, 255 unknown (a desktop), 0 on battery
        if self.platform.startswith("linux"):
            mains = [p for p in glob.glob(os.path.join(self.power_dir, "*")) if _read(p, "type") in ("Mains", "USB")]
            if not mains:  # a desktop, or no information: treat it as on power
                return True
            return any(_read(p, "online") == "1" for p in mains)
        return True  # macOS: caffeinate -s already holds only on power

    def hold(self):
        if self.platform == "win32":
            self._kernel().SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        elif self.platform == "darwin":
            if not self.which("caffeinate"):
                return
            self.proc = self.popen(["caffeinate", "-s", "-w", str(self.pid)])
        else:
            if not self.which("systemd-inhibit"):
                return
            self.proc = self.popen(["systemd-inhibit", "--what=idle:sleep", "--who=homebrain",
                                    "--why=the assistant is running", "--mode=block",
                                    "tail", f"--pid={self.pid}", "-f", "/dev/null"])
        self.held = True

    def release(self):
        if self.platform == "win32":
            self._kernel().SetThreadExecutionState(ES_CONTINUOUS)
        elif self.proc:
            self.proc.terminate()
            self.proc = None
        self.held = False

    def tick(self):
        ac = self.on_ac()
        if ac and not self.held:
            self.hold()
        elif not ac and self.held:
            self.release()
        return self.held


def _read(folder, name):
    try:
        with open(os.path.join(folder, name)) as f:
            return f.read().strip()
    except OSError:
        return ""


def start(enabled, log=lambda *a: None, every=CHECK_EVERY):
    """Starts the keeper in a thread of its own (on Windows the state belongs to the thread). None when off."""
    if not enabled:
        return None
    keeper, stop = Awake(), threading.Event()

    def loop():
        while not stop.is_set():
            try:
                was = keeper.held
                if keeper.tick() != was:  # one line when the hold starts or ends, to check it without admin rights
                    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} keep awake: "
                          + ("on (power)" if keeper.held else "off (battery)"), flush=True)
            except Exception as e:  # keeping awake must never stop the bot
                log("errors.log", f"keep awake: {e}")
                return
            stop.wait(every)
    threading.Thread(target=loop, daemon=True, name="keep-awake").start()
    keeper.stop = stop
    return keeper
