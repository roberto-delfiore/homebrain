#!/bin/sh
# Kept for old instructions: same as python3 install.py uninstall.
exec python3 "$(dirname "$0")/install.py" uninstall "$@"
