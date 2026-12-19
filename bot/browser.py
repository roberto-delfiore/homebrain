#!/usr/bin/env python3
"""Opens and closes Chrome for a browser task of the agent (Claude in Chrome). Standard library only.

    browser.py status   is Chrome installed and running?
    browser.py open     starts Chrome with the usual profile if it is not running, and remembers that it did
    browser.py close    quits Chrome, but only if `open` started it: a Chrome the person opened stays open
    browser.py front    brings Chrome to the front (macOS): a tab in a hidden window can freeze and ignore clicks

The guard lets the agent run this file (hooks/guard.py), and the agent may not change it.
"""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portable  # noqa: E402

MARKER = os.path.join(tempfile.gettempdir(), "homebrain-chrome-opened")


def running(run=subprocess.run):
    if portable.windows():
        out = run(["tasklist", "/FI", "IMAGENAME eq chrome.exe", "/NH"], capture_output=True, text=True).stdout or ""
        return "chrome.exe" in out.lower()
    names = ["Google Chrome"] if portable.macos() else ["chrome", "chromium", "chromium-browser"]
    return any(run(["pgrep", "-x", n], capture_output=True).returncode == 0 for n in names)


def quit_chrome(run=subprocess.run):
    if portable.macos():
        cmd = ["osascript", "-e", 'quit app "Google Chrome"']
    elif portable.windows():
        cmd = ["taskkill", "/IM", "chrome.exe"]  # without /F: Chrome closes its windows as when you click X
    else:
        for n in ("chrome", "chromium", "chromium-browser"):
            run(["pkill", "-TERM", "-x", n], capture_output=True)
        return
    run(cmd, capture_output=True)


def main(argv, run=subprocess.run, popen=subprocess.Popen, wait=3):
    cmd = argv[0] if argv else ""
    chrome = portable.find_chrome()
    if cmd == "status":
        print(f"installed: {chrome or 'no'}; running: {'yes' if chrome and running(run) else 'no'}")
        return 0
    if cmd == "open":
        if not chrome:
            print(f"Chrome is not installed. Download: {portable.CHROME_DOWNLOAD}")
            return 1
        if running(run):
            print("Chrome is already open (the person's own: leave it open at the end)")
            return 0
        portable.start_detached(portable.chrome_command(chrome), popen)
        with open(MARKER, "w") as f:
            f.write(str(time.time()))
        time.sleep(wait)  # the extension connects a few seconds after Chrome starts
        print("Chrome opened. Run 'browser.py close' when the browser task is done.")
        return 0
    if cmd == "front":
        if not portable.macos():
            print("Bring the Chrome window to the front by hand: this works only on a Mac")
            return 1
        run(["osascript", "-e", 'tell application "Google Chrome" to activate'], capture_output=True, timeout=30)
        print("Chrome is in front. Reload the tab and check it answers before you click again.")
        return 0
    if cmd == "close":
        if not os.path.exists(MARKER):
            print("Chrome was not opened by me: left open")
            return 0
        os.remove(MARKER)
        quit_chrome(run)
        print("Chrome closed")
        return 0
    print(__doc__.strip())
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
