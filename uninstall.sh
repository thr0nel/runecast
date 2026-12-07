#!/usr/bin/env bash
# Remove RuneCast's autostart and desktop entries. Keeps the venv and your runes.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [ -x ".venv/bin/python" ]; then
    ".venv/bin/python" tools/autostart_linux.py disable || true
fi

DESKTOP="$HOME/.local/share/applications/runecast.desktop"
if [ -f "$DESKTOP" ]; then
    rm -f "$DESKTOP"
    echo "Удалён $DESKTOP"
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
    fi
fi

if [ -x "firefox/uninstall.sh" ]; then
    echo
    echo "Удаляю RuneCast для Firefox..."
    ./firefox/uninstall.sh || true
fi

echo "Автозапуск и меню удалены. Конфиг и .venv оставлены."
echo "Полное удаление: rm -rf \"$DIR\" \"$HOME/.config/RuneCast\""
