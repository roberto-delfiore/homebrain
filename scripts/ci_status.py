#!/usr/bin/env python3
"""Waits for the online tests (GitHub Actions, workflow test.yml) of a commit and says how they went.

    python3 scripts/ci_status.py [commit] [--wait MINUTES]     exit code 0 only when they passed

Reads the public API with curl (on macOS and Windows already), no login. Only runs of that exact commit count.
"""
import argparse, json, os, re, subprocess, sys, time

EVERY = 120  # seconds: without a login GitHub answers 60 times an hour, for everything on this network
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, check=True).stdout.strip()


def runs(slug, sha):
    url = f"https://api.github.com/repos/{slug}/actions/workflows/test.yml/runs?head_sha={sha}"
    r = subprocess.run(["curl", "-sSf", "-m", "20", url], capture_output=True, text=True)
    if r.returncode:
        raise OSError(r.stderr.strip()[-200:])
    return json.loads(r.stdout)["workflow_runs"]


def verdict(found):
    """"passed", "failed" or "waiting". Every run of the commit must pass (a branch and a tag make one each); one
    that was cancelled (no machine available) proves nothing, so it counts only if no other run passed."""
    if not found or any(r["status"] != "completed" for r in found):
        return "waiting"
    ended = [r["conclusion"] for r in found if r["conclusion"] != "cancelled"]
    return "passed" if ended and all(c == "success" for c in ended) else "failed"


def wait(sha, minutes, fetch=runs, sleep=time.sleep, out=print):
    slug = re.search(r"github\.com[:/](.+?)(?:\.git)?$", git("remote", "get-url", "origin"))
    if not slug:
        out("origin is not on GitHub: no online tests to read")
        return False
    end, state, found = time.time() + minutes * 60, "waiting", []
    while True:
        try:
            found = fetch(slug.group(1), sha)
            state = verdict(found)
        except (OSError, ValueError, KeyError) as e:
            out(f"GitHub did not answer: {e}")
        if state != "waiting" or time.time() >= end:
            break
        sleep(EVERY)
    out(f"Online tests of {sha[:7]}: " + {"waiting": "no result yet (is the commit pushed?)"}.get(state, state))
    for r in found:
        out(f"  {r['head_branch']}: {r['conclusion'] or r['status']}  {r['html_url']}")
    if state == "failed":
        out("  Open the link: \"not acquired by Runner\" means that no machine was free and no test ran. Run it again.")
    return state == "passed"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("commit", nargs="?", default="HEAD")
    ap.add_argument("--wait", type=float, default=15, metavar="MINUTES", help="how long to wait (default %(default)s)")
    a = ap.parse_args()
    sys.exit(0 if wait(git("rev-parse", a.commit + "^{commit}"), a.wait) else 1)


if __name__ == "__main__":
    main()
