#!/usr/bin/env bash
# RuneCast installer for Linux / Hyprland (Wayland)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

MODE="ask"          # ask | yes | no  (autostart / enable)
RUN_MODE="ask"      # ask | yes | no
for arg in "$@"; do
    case "$arg" in
        --yes) MODE="yes" ;;
        --no-autostart) MODE="no" ;;
        --run) RUN_MODE="yes" ;;
        --no-run) RUN_MODE="no" ;;
        -h|--help)
            echo "usage: ./install.sh [--yes|--no-autostart] [--run|--no-run]"
            exit 0
            ;;
        *) echo "Неизвестный аргумент: $arg" >&2; exit 2 ;;
    esac
done

echo
echo "  RuneCast — установка (Linux)"
echo "  ============================"
echo

if ! command -v python3 >/dev/null 2>&1; then
    echo "[ОШИБКА] Не найден python3. Установите Python 3.10+."
    exit 1
fi
if ! python3 -c "import venv" >/dev/null 2>&1; then
    echo "[ОШИБКА] Нет модуля venv. Установите пакет python3-venv."
    exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
    echo "Создаю виртуальное окружение..."
    python3 -m venv .venv
fi

echo "Устанавливаю зависимости (PySide6)..."
".venv/bin/python" -m pip install --disable-pip-version-check --quiet --upgrade pip
".venv/bin/python" -m pip install --disable-pip-version-check -r requirements.txt

chmod +x run.sh install.sh uninstall.sh tools/autostart_linux.py 2>/dev/null || true

# Desktop menu entry (rofi/wofi etc. pick it up).
APPS="$HOME/.local/share/applications"
mkdir -p "$APPS"
cat > "$APPS/runecast.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=RuneCast
Comment=Рисование рун на рабочем столе
Exec="$DIR/run.sh" --settings
Icon=$DIR/assets/icon.png
Terminal=false
Categories=Utility;
StartupWMClass=runecast
EOF
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS" >/dev/null 2>&1 || true
fi

echo
ENABLE=""
if [ "$MODE" = "yes" ]; then
    ENABLE="y"
elif [ "$MODE" = "no" ]; then
    ENABLE="n"
else
    read -r -p "Включить RuneCast (Win+D — руны на рабочем столе) и автозапуск при входе? [Y/n] " ENABLE
fi
case "$ENABLE" in
    n|N|no|No|NO)
        ".venv/bin/python" tools/autostart_linux.py disable || true
        ;;
    *)
        ".venv/bin/python" tools/autostart_linux.py enable
        echo "Автозапуск и Win+D включены (отключить: ./install.sh и выбрать n, либо ./uninstall.sh)."
        ;;
esac

echo
RUNNOW=""
if [ "$RUN_MODE" = "yes" ]; then
    RUNNOW="y"
elif [ "$RUN_MODE" = "no" ]; then
    RUNNOW="n"
else
    read -r -p "Запустить RuneCast сейчас? [Y/n] " RUNNOW
fi
case "$RUNNOW" in
    n|N|no|No|NO)
        echo "Запуск: $DIR/run.sh"
        ;;
    *)
        nohup "$DIR/run.sh" --settings >/dev/null 2>&1 &
        echo "RuneCast запущен, настройки открыты."
        ;;
esac

echo
echo "Готово."
echo "  Сетка рун: Win+D"
echo "  Настройки: Win+Shift+D, приложение RuneCast в меню, либо ./run.sh --settings"
echo "  Скрытый запуск: ./run.sh --hidden"
echo "  Убрать автозапуск/клавиши: ./uninstall.sh"
echo
