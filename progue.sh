#!/bin/sh
# Launcher for PRogue from a checkout: finds Python 3.10+ with curses and starts the game in its
# window (pygame-ce), or in the terminal with --terminal or when no window can open.
# Arguments are passed through (e.g. ./progue.sh --terminal, ./progue.sh --data-dir, ./progue.sh --help).
# Set PYTHON to pick an interpreter: PYTHON=python3.13 ./progue.sh
set -eu

# Resolve the folder this script lives in, following symlinks, so it can be linked onto PATH.
script=$0
while [ -L "$script" ]; do
    target=$(readlink "$script")
    case $target in
        /*) script=$target ;;
        *) script=$(dirname "$script")/$target ;;
    esac
done
here=$(cd "$(dirname "$script")" && pwd)

check='import sys, curses; sys.exit(0 if sys.version_info >= (3, 10) else 3)'

if [ -n "${PYTHON:-}" ]; then
    candidates=$PYTHON
else
    candidates="python3 python python3.14 python3.13 python3.12 python3.11 python3.10"
fi

python=
for candidate in $candidates; do
    command -v "$candidate" >/dev/null 2>&1 || continue
    if "$candidate" -c "$check" >/dev/null 2>&1; then
        python=$candidate
        break
    fi
done

if [ -z "$python" ]; then
    echo "PRogue needs Python 3.10 or newer with the curses module." >&2
    echo "Install it (e.g. 'sudo apt install python3'), or set PYTHON to one that has it." >&2
    exit 1
fi

terminal=
for arg in "$@"; do
    [ "$arg" = "--terminal" ] && terminal=1
done

if [ -n "$terminal" ] && [ -t 1 ]; then
    cols=$(tput cols 2>/dev/null || echo 80)
    if [ "$cols" -lt 80 ]; then
        echo "Note: the terminal is $cols columns wide; 80 or more is recommended." >&2
    fi
fi

exec "$python" "$here/pRoguelike.py" "$@"
