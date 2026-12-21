#!/usr/bin/env python3
"""Signs a release: writes release/MANIFEST (version, declared sensitive changes, sha256 of every file) and
release/MANIFEST.sig, then commits them. Steps and key handling: docs/release.md.

    python3 scripts/sign_release.py --check [--no-ci]     waits for the online tests, runs all tests here; no key needed
    python3 scripts/sign_release.py [--key ~/.ssh/homebrain_release] [--yes] [--no-commit]

Who prepares the release runs --check, who holds the key only signs: that takes seconds, and it is refused unless
--check has passed on this very commit.
"""
import argparse, io, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "bot"), os.path.join(ROOT, "scripts")]
import ci_status, update  # noqa: E402,E401


def git(*args, raw=False):
    r = subprocess.run(["git", "-C", ROOT, *args], capture_output=True)
    if r.returncode:
        sys.exit(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout if raw else r.stdout.decode().strip()


def checked_file():
    """Where --check notes the commit that passed: in the git folder, so it is never committed."""
    return os.path.join(git("rev-parse", "--absolute-git-dir"), "homebrain-release-checked")


def was_checked(head):
    try:
        with open(checked_file()) as f:
            return f.read().strip() == head
    except OSError:
        return False


def check(head, ci=True):
    """Exits with the reason when a test fails, online or here; else notes that this commit may be signed."""
    if ci and not ci_status.wait(head, 15):
        sys.exit("Not ready: push this commit to a branch and wait until its online tests pass.")
    print("Running the tests: a release that fails them is not signed.", flush=True)
    if subprocess.run(["bash", os.path.join(ROOT, "scripts", "test.sh")],
                      env={**os.environ, "PYTHON": sys.executable}).returncode:
        sys.exit("Not ready: the tests fail.")
    if git("rev-parse", "HEAD") != head or git("status", "--porcelain"):
        sys.exit("Not ready: the files changed during the tests.")
    with open(checked_file(), "w") as f:
        f.write(head + "\n")
    print(f"{head[:7]} is ready. Now whoever holds the key runs: python3 scripts/sign_release.py")


def tree(rev, dest):
    return update.unpack(git("archive", "--format=zip", "--prefix=homebrain/", rev, raw=True), dest)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", default="~/.ssh/homebrain_release", help="private key (default %(default)s)")
    ap.add_argument("--yes", action="store_true", help="declare the sensitive changes without asking")
    ap.add_argument("--no-commit", action="store_true", help="write the two files, do not commit them")
    ap.add_argument("--check", action="store_true", help="run every check on this commit and sign nothing")
    ap.add_argument("--no-ci", action="store_true", help="with --check: skip the online tests (a fork without them)")
    a = ap.parse_args()
    key = os.path.expanduser(a.key)
    if git("status", "--porcelain"):
        sys.exit("The working tree is not clean: commit or stash first, the manifest must match the commit.")
    head = git("rev-parse", "HEAD")
    if a.check:
        return check(head, not a.no_ci)
    if not was_checked(head):
        sys.exit("Not signed: this commit has not been checked. First: python3 scripts/sign_release.py --check")
    if not os.path.isfile(key):
        sys.exit(f"No key at {key}: see docs/release.md")
    keygen = update.find_ssh_keygen() or sys.exit("ssh-keygen not found")
    version = update.local_version(ROOT) or sys.exit("VERSION is missing or not X.Y.Z")
    tags = [t for t in git("tag", "--list", "v*", "--sort=-v:refname").splitlines() if t != "v" + version]
    with tempfile.TemporaryDirectory() as tmp:
        new = tree("HEAD", os.path.join(tmp, "new"))
        old = tree(tags[0], os.path.join(tmp, "old")) if tags else ""
        flags, _ = update.scan(update.changed_files(old, new), update.known_hosts(old) if old else set())
        flags = {f for f in flags if f[0] != "large"}
        before = update.parse_manifest((update._read(os.path.join(old, update.MANIFEST)) or b"").decode()) \
            if old else {"sensitive": set()}
        fresh = sorted(flags - before["sensitive"])
        print(f"Release {version}, compared with {tags[0] if tags else 'nothing (first release)'}.")
        if fresh:
            print("Sensitive changes this release declares (installs accept them only because you sign them):")
            for code, detail in fresh:
                print(f"  {code}: {detail}")
            if not a.yes and input("Are these changes intended? [y/N] ").strip().lower() not in ("y", "yes"):
                sys.exit("Not signed.")
        signers = os.path.join(old, update.SIGNERS) if old and update.has_key(
            (update._read(os.path.join(old, update.SIGNERS)) or b"").decode()) else os.path.join(new, update.SIGNERS)
        text = update.build_manifest(new, version, before["sensitive"] | flags)
        manifest = os.path.join(ROOT, update.MANIFEST)
        with open(manifest, "w", newline="\n") as f:
            f.write(text)
        sig = manifest + ".sig"
        if os.path.exists(sig):
            os.remove(sig)
        subprocess.run([keygen, "-Y", "sign", "-n", update.NAMESPACE, "-f", key, manifest], check=True)
        # the key the installs have now (the previous release's) must accept it
        r = subprocess.run([keygen, "-Y", "verify", "-f", signers, "-I", update.PRINCIPAL, "-n", update.NAMESPACE,
                            "-s", sig], input=text.encode(), capture_output=True)
        if r.returncode:
            sys.exit("The signature does not match the published key in release/allowed_signers: " +
                     r.stderr.decode(errors="replace").strip())
    if a.no_commit:
        print("Written release/MANIFEST and release/MANIFEST.sig (not committed).")
        return
    git("add", update.MANIFEST, update.SIGNATURE)
    git("commit", "-q", "-m", f"Release {version}")
    print(f"Committed. Now: git tag v{version} && git push origin HEAD:main && git push origin v{version} && "
          "python3 scripts/ci_status.py")


if __name__ == "__main__":
    main()
