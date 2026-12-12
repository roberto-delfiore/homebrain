#!/bin/sh
# Kept for old instructions: same as python3 install.py add-profile NAME (--remove NAME removes it).
exec python3 "$(dirname "$0")/install.py" add-profile "$@"
