#!/usr/bin/env bash
# Start/open RuneCast from this checkout.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$DIR/.venv/bin/python"
if [ ! -x "$PY" ]; then
    echo "RuneCast ещё не установлен. Запустите ./install.sh" >&2
    exit 1
fi

# Win+D: open/toggle the grid (start the app on demand if it is not running).
if [ "${1:-}" = "--open" ]; then
    if "$PY" "$DIR/run.py" --trigger open >/dev/null 2>&1; then
        exit 0
    fi
    exec "$PY" "$DIR/run.py" --open
fi

# Win+Shift+D: open the settings (or start the app with settings).
if [ "${1:-}" = "--settings" ]; then
    if "$PY" "$DIR/run.py" --trigger settings >/dev/null 2>&1; then
        exit 0
    fi
    exec "$PY" "$DIR/run.py" --settings
fi

exec "$PY" "$DIR/run.py" "$@"
