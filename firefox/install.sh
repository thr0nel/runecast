#!/bin/sh
# Install RuneCast for Firefox: native messaging host, launcher and new-tab
# extension.  No root is needed; the release Firefox build simply cannot keep
# an unsigned add-on permanently, so the launcher installs it as a temporary
# add-on each time it starts a fresh browser process.

set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/runecast-firefox"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
NMH_LEGACY="$HOME/.mozilla/native-messaging-hosts"
NMH_XDG="$CONFIG_HOME/mozilla/native-messaging-hosts"
FIREFOX_DESKTOP="/usr/share/applications/firefox.desktop"
WRAPPER="$BIN_DIR/firefox-rune"

say() {
    printf '%s\n' "$*"
}

mkdir -p "$DATA" "$DATA/host" "$BIN_DIR" "$APPS_DIR" "$NMH_LEGACY" "$NMH_XDG"

say "• собираю иконки и XPI…"
/usr/bin/python3 "$ROOT/tools/make_icons.py" >/dev/null
XPI=$(/usr/bin/python3 "$ROOT/tools/build.py")
say "  $(basename "$XPI")"

say "• копирую расширение и мост…"
rm -rf "$DATA/extension"
cp -a "$ROOT/extension" "$DATA/extension"
cp "$ROOT/host/runecast_firefox_host.py" "$DATA/host/runecast_firefox_host.py"
cp "$XPI" "$DATA/runecast_firefox.xpi"
cp "$ROOT/tools/install_temp.py" "$DATA/install_temp.py"
cp "$ROOT/tools/prepare_profile.py" "$DATA/prepare_profile.py"
cp "$ROOT/tools/firefox-rune" "$DATA/firefox-rune"
chmod 755 "$DATA/host/runecast_firefox_host.py" "$DATA/install_temp.py" \
    "$DATA/prepare_profile.py" "$DATA/firefox-rune"

say "• ставлю launcher в $WRAPPER…"
cp "$DATA/firefox-rune" "$WRAPPER"
chmod 755 "$WRAPPER"

say "• ставлю шим firefox в $BIN_DIR/firefox…"
FIREFOX_SHIM="$BIN_DIR/firefox"
if [ -e "$FIREFOX_SHIM" ] || [ -L "$FIREFOX_SHIM" ]; then
    if ! grep -q 'RuneCast extension' "$FIREFOX_SHIM" 2>/dev/null; then
        if [ ! -e "$FIREFOX_SHIM.pre-runecast" ] && [ ! -L "$FIREFOX_SHIM.pre-runecast" ]; then
            cp -a "$FIREFOX_SHIM" "$FIREFOX_SHIM.pre-runecast"
        fi
    fi
fi
cp "$DATA/firefox-rune" "$FIREFOX_SHIM"
chmod 755 "$FIREFOX_SHIM"

say "• регистрирую native messaging host…"
/usr/bin/python3 - "$DATA/host/runecast_firefox_host.py" "$NMH_LEGACY" "$NMH_XDG" <<'PY'
import json
import pathlib
import sys

host = sys.argv[1]
targets = sys.argv[2:]
manifest = {
    "name": "runecast_firefox",
    "description": "RuneCast command bridge for Firefox",
    "path": host,
    "type": "stdio",
    "allowed_extensions": ["runecast@thronel.local"],
}
payload = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
for target in targets:
    path = pathlib.Path(target) / "runecast_firefox.json"
    path.write_text(payload, encoding="utf-8")
    print(f"  {path}")
PY

say "• обновляю ярлык Firefox (пользовательский, без root)…"
DESKTOP="$APPS_DIR/firefox.desktop"
if [ -f "$DESKTOP" ] && grep -q 'firefox-rune' "$DESKTOP" 2>/dev/null; then
    :
elif [ -f "$DESKTOP" ] && [ ! -f "$DESKTOP.pre-runecast" ]; then
    cp "$DESKTOP" "$DESKTOP.pre-runecast"
fi

/usr/bin/python3 - "$FIREFOX_DESKTOP" "$DESKTOP" "$WRAPPER" <<'PY'
import pathlib
import re
import sys

source = pathlib.Path(sys.argv[1])
target = pathlib.Path(sys.argv[2])
wrapper = sys.argv[3]

if source.exists():
    text = source.read_text(encoding="utf-8")
else:
    text = """[Desktop Entry]
Version=1.0
Type=Application
Name=Firefox
Exec=/usr/bin/firefox %u
Terminal=false
Icon=firefox
StartupWMClass=firefox
Categories=Network;WebBrowser;
MimeType=text/html;text/xml;application/xhtml+xml;x-scheme-handler/http;x-scheme-handler/https;
StartupNotify=true
"""

needle = re.compile(r'^Exec=(?:"[^"]*firefox[^"]*"|\S*firefox)', re.MULTILINE)
text = needle.sub(f'Exec="{wrapper}"', text)

if "X-RuneCast=true" not in text:
    text = text.replace("[Desktop Entry]\n", "[Desktop Entry]\nX-RuneCast=true\n", 1)

target.write_text(text, encoding="utf-8")
print(f"  {target}")
PY

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

if command -v xdg-settings >/dev/null 2>&1; then
    xdg-settings set default-web-browser firefox.desktop >/dev/null 2>&1 || true
fi

say "• добавляю пункт меню RuneCast…"
cat > "$APPS_DIR/runecast-firefox.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=RuneCast — поле рун в Firefox
Comment=Открыть новую вкладку Firefox с полем рун RuneCast
Exec=$WRAPPER --new-window about:newtab
Icon=$DATA/extension/icons/icon-128.png
Terminal=false
Categories=Utility;
StartupNotify=true
EOF
chmod 644 "$APPS_DIR/runecast-firefox.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

say "• проверяю мост…"
/usr/bin/python3 - "$DATA/host/runecast_firefox_host.py" <<'PY' || true
import json
import struct
import subprocess
import sys

host = sys.argv[1]
request = json.dumps({"cmd": "ping"}).encode("utf-8")
data = struct.pack("<I", len(request)) + request
try:
    proc = subprocess.run(
        [host], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10
    )
    raw = proc.stdout
    if len(raw) >= 4:
        length = struct.unpack("<I", raw[:4])[0]
        payload = json.loads(raw[4:4 + length].decode("utf-8"))
        if payload.get("ok"):
            print(f"  мост работает: {payload.get('runes', 0)} рун, {payload.get('config')}")
        else:
            print(f"  мост ответил ошибкой: {payload.get('error')}")
    else:
        print("  мост не ответил")
except Exception as exc:  # noqa: BLE001
    print(f"  проверка моста не удалась: {exc}")
PY

say ""
say "Готово."
say "  Расширение:        $DATA/runecast_firefox.xpi"
say "  Native host:       $NMH_LEGACY/runecast_firefox.json"
say "  Launcher Firefox:  $WRAPPER"
say ""
say "Firefox запускается через ярлык «Firefox» (он теперь пользовательский)."
say "Если Firefox уже открыт — закройте и откройте его заново:"
say "расширение ставится временно при каждом старте процесса."
say ""
say "Проверка: откройте новую вкладку (Ctrl+T) или новое окно (Ctrl+N) —"
say "должно появиться поле рун."
say "Руны и команды по-прежнему задаются в RuneCast: Win+Shift+D."
say ""

if command -v notify-send >/dev/null 2>&1; then
    notify-send -a RuneCast -i "$DATA/extension/icons/icon-128.png" \
        "RuneCast для Firefox установлен" \
        "Перезапустите Firefox, чтобы включить поле рун на новой вкладке." \
        >/dev/null 2>&1 || true
fi
