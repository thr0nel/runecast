#!/bin/sh
# Remove RuneCast for Firefox.  The RuneCast config and the runecast program
# itself are left untouched.

set -eu

DATA="${XDG_DATA_HOME:-$HOME/.local/share}/runecast-firefox"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
NMH_LEGACY="$HOME/.mozilla/native-messaging-hosts"
NMH_XDG="$CONFIG_HOME/mozilla/native-messaging-hosts"

say() {
    printf '%s\n' "$*"
}

say "• удаляю launcher…"
rm -f "$BIN_DIR/firefox-rune"

FIREFOX_SHIM="$BIN_DIR/firefox"
if [ -e "$FIREFOX_SHIM.pre-runecast" ] || [ -L "$FIREFOX_SHIM.pre-runecast" ]; then
    mv "$FIREFOX_SHIM.pre-runecast" "$FIREFOX_SHIM"
    say "  пользовательский firefox восстановлен"
elif [ -f "$FIREFOX_SHIM" ] && grep -q 'RuneCast extension' "$FIREFOX_SHIM" 2>/dev/null; then
    rm -f "$FIREFOX_SHIM"
fi

rm -f "$APPS_DIR/runecast-firefox.desktop"

DESKTOP="$APPS_DIR/firefox.desktop"
if [ -f "$DESKTOP.pre-runecast" ]; then
    mv "$DESKTOP.pre-runecast" "$DESKTOP"
    say "  ярлык Firefox восстановлен"
elif [ -f "$DESKTOP" ] && grep -q 'firefox-rune' "$DESKTOP" 2>/dev/null; then
    rm -f "$DESKTOP"
    say "  пользовательский ярлык Firefox удалён"
fi

say "• удаляю native messaging host…"
rm -f "$NMH_LEGACY/runecast_firefox.json"
rm -f "$NMH_XDG/runecast_firefox.json"

say "• удаляю файлы расширения…"
rm -rf "$DATA"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

say ""
say "Готово. Конфиг RuneCast (~/.config/RuneCast) не тронут."
say "После перезапуска Firefox поле рун исчезнет."
