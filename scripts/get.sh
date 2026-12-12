#!/bin/sh
# One-line install for macOS and Linux, no git needed:
#
#   curl -fsSL https://raw.githubusercontent.com/roberto-delfiore/homebrain/main/scripts/get.sh | bash
#
# Downloads homebrain into ~/homebrain, checks python3 and Claude Code, then starts the guided setup (install.py).
# Run it again to update in place: .env, logs and your vault are kept.
#
#   HOMEBRAIN_DIR=/some/folder   install somewhere else
#   HOMEBRAIN_REF=v1.0           a branch or tag instead of main
#   HOMEBRAIN_DRY_RUN=1          print what it would do and change nothing
#   HOMEBRAIN_LANG=it|en         language of the messages and of the setup (default: the system's)
#   HOMEBRAIN_YES=1              unattended: no question at all, install.py runs with --yes (so does: | bash -s -- --yes)
set -eu

REPO_URL="${HOMEBRAIN_REPO:-https://github.com/roberto-delfiore/homebrain}"
REF="${HOMEBRAIN_REF:-main}"
DIR="${HOMEBRAIN_DIR:-$HOME/homebrain}"
DRY="${HOMEBRAIN_DRY_RUN:-0}"

say() { printf '%s\n' "$*"; }
# The messages speak the language of the system (or HOMEBRAIN_LANG); install.py asks again as its first step
case "${HOMEBRAIN_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in it*|IT*) L=it ;; *) L=en ;; esac
tr_() { if [ "$L" = it ]; then printf '%s' "$2"; else printf '%s' "$1"; fi; }
die() { printf '\nerror: %s\n' "$*" >&2; exit 1; }
run() { if [ "$DRY" = 1 ]; then say "   would run: $*"; else "$@"; fi; }

# Everything is in a function, so a download cut halfway runs nothing
main() {
  YES="${HOMEBRAIN_YES:-0}"
  for a in "$@"; do case "$a" in -y|--yes) YES=1 ;; esac; done
  if [ "$YES" = 1 ]; then
    case " $* " in *" --yes "*|*" -y "*) ;; *) set -- "$@" --yes ;; esac
  fi
  say "== Python"
  PY=""
  for candidate in /usr/bin/python3 python3; do
    if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
      PY="$(command -v "$candidate")"
      break
    fi
  done
  if [ -z "$PY" ]; then
    case "$(uname -s)" in
      Darwin) die "$(tr_ "macOS needs its command line tools for python3. Run: xcode-select --install
         wait until it finishes, then run this command again." "macOS ha bisogno dei suoi strumenti a riga di comando per python3. Esegui: xcode-select --install
         aspetta che finisca, poi rilancia questo comando.")" ;;
      *) die "$(tr_ "python3 3.9 or newer is needed. Install it with your package manager, for example:" "serve python3 3.9 o più recente. Installalo con il gestore di pacchetti, per esempio:")
         sudo apt install python3   (Debian, Ubuntu)
         sudo dnf install python3   (Fedora)
         sudo pacman -S python      (Arch)
         $(tr_ "then run this command again." "poi rilancia questo comando.")" ;;
    esac
  fi
  say "   $PY ($("$PY" -V 2>&1))"

  say "== Claude Code"
  if ! command -v claude >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/claude" ]; then
    say "   $(tr_ "not found, installing it with the official installer" "non trovato, lo installo con l'installer ufficiale") (https://claude.ai/install.sh)"
    run sh -c 'curl -fsSL https://claude.ai/install.sh | bash'
    # The installer updates PATH for new terminals only: use it from here, so nothing has to be run twice
    export PATH="$HOME/.local/bin:$PATH"
    if [ "$YES" = 1 ]; then  # nobody to log in: the setup checks the login (or uses CLAUDE_CODE_OAUTH_TOKEN)
      say "   $(tr_ "unattended: log in later with 'claude', or set CLAUDE_CODE_OAUTH_TOKEN" "senza domande: accedi dopo con 'claude', o imposta CLAUDE_CODE_OAUTH_TOKEN")"
    elif [ "$DRY" = 1 ]; then
      say "   $(tr_ "would open claude to log in, then go on" "aprirei claude per l'accesso, poi andrei avanti")"
      exit 0
    else
      say ""
      say "   $(tr_ "Claude Code opens now: log in with your Claude account in the browser," "Ora si apre Claude Code: accedi con il tuo account Claude nel browser,")"
      say "   $(tr_ "then type /exit to come back here and finish the setup." "poi scrivi /exit per tornare qui e finire l'installazione.")"
      printf '   %s ' "$(tr_ "Press Enter to open it" "Premi Invio per aprirlo")"; read -r _ </dev/tty
      claude </dev/tty
      say ""
    fi
  fi
  say "   $(tr_ found trovato)"

  say "== Download"
  if [ -d "$DIR/.git" ]; then
    say "   $DIR $(tr_ "is a git clone: update it with 'git pull' there. Using it as it is." "è un clone git: aggiornalo lì con 'git pull'. Lo uso così com'è.")"
  else
    say "   $REPO_URL ($REF) into $DIR"
    TMP="$(mktemp -d)"
    trap 'rm -rf "$TMP"' EXIT
    run sh -c "curl -fsSL '$REPO_URL/archive/$REF.tar.gz' | tar -xz -C '$TMP' --strip-components=1"
    run mkdir -p "$DIR"
    # Copying over the old files keeps what is only yours there: .env, .env.<name>, logs
    run cp -R "$TMP/." "$DIR/"
    rm -rf "$TMP"  # exec below skips the EXIT trap
  fi

  say "== $(tr_ Setup Installazione)"
  if [ "$DRY" = 1 ]; then
    say "   would run: cd $DIR && $PY install.py $*"
    exit 0
  fi
  cd "$DIR"
  # Piped from curl, stdin is the script itself: the questions read the terminal instead
  if [ "$YES" != 1 ] && (: </dev/tty) 2>/dev/null; then
    exec "$PY" install.py "$@" </dev/tty
  fi
  exec "$PY" install.py "$@"
}

main "$@"
