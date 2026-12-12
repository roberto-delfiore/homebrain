#!/bin/bash
# Runs every test: the bot, the approval hook, the automations and the installer. No network, no tokens, no real `claude`.
# Needs only the python3 that ships with macOS (3.9) or any newer one.
set -euo pipefail
cd "$(dirname "$0")/.."

# -B everywhere: no .pyc files, they would carry absolute paths of the machine that ran the tests.
PY="${PYTHON:-python3}"
"$PY" -B -I -c 'import sys
for f in sys.argv[1:]:
    compile(open(f).read(), f, "exec")' install.py bot/*.py automations/*.py hooks/guard.py scripts/sign_release.py
for f in install.sh uninstall.sh add-profile.sh scripts/get.sh; do sh -n "$f"; done

# The tests never read your own .env (an installed copy has one): settings come only from what each test sets.
AGENT_ENV_DIR="$(mktemp -d)"
export AGENT_ENV_DIR
trap 'rmdir "$AGENT_ENV_DIR"' EXIT
"$PY" -B -W ignore -I -m unittest discover -s tests "$@"
"$PY" -B -W ignore -I -m unittest discover -s hooks "$@"
