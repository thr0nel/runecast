#!/usr/bin/env python3
"""Enable/disable start-at-login for a source checkout (stdlib only).

On Hyprland this adds a clearly marked block to ~/.config/hypr/hyprland.lua
(or hyprland.conf). On other desktops it writes the standard XDG autostart file.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
RUN_SH = PROJECT / "run.sh"
LUA = Path.home() / ".config/hypr/hyprland.lua"
CONF = Path.home() / ".config/hypr/hyprland.conf"
XDG = Path.home() / ".config/autostart/runecast.desktop"

START = "-- >>> RuneCast autostart >>>"
END = "-- <<< RuneCast autostart <<<"
CONF_START = "# >>> RuneCast autostart >>>"
CONF_END = "# <<< RuneCast autostart <<<"
BIND_START = "-- >>> RuneCast keybinds >>>"
BIND_END = "-- <<< RuneCast keybinds <<<"
CONF_BIND_START = "# >>> RuneCast keybinds >>>"
CONF_BIND_END = "# <<< RuneCast keybinds <<<"
RULE_START = "-- >>> RuneCast window rules >>>"
RULE_END = "-- <<< RuneCast window rules <<<"
CONF_RULE_START = "# >>> RuneCast window rules >>>"
CONF_RULE_END = "# <<< RuneCast window rules <<<"


def lua_quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def strip_block(text: str, start: str, end: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    skipping = False
    for line in lines:
        if line.strip() == start:
            skipping = True
            continue
        if line.strip() == end:
            skipping = False
            continue
        if not skipping:
            out.append(line)
    return "\n".join(out).rstrip() + "\n"


def enable_lua(path: Path) -> None:
    backup = path.with_suffix(".lua.runecast.bak")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    text = strip_block(text, START, END)
    command = lua_quote(f'"{RUN_SH}" --hidden')
    lines = text.splitlines()

    # Prefer adding the command to an existing hyprland.start handler. A second
    # hl.on(...) registration may overwrite the user's main startup handler on
    # some Hyprland Lua builds.
    insert_at = None
    for i, line in enumerate(lines):
        if 'hl.on("hyprland.start"' in line and "function" in line:
            insert_at = i + 1
            break

    inline = [
        START,
        f'    hl.exec_cmd("{command}")',
        END,
    ]
    if insert_at is not None:
        lines[insert_at:insert_at] = inline
        text = "\n".join(lines) + "\n"
    else:
        block = [
            START,
            'hl.on("hyprland.start", function()',
            f'    hl.exec_cmd("{command}")',
            "end)",
            END,
        ]
        text = text.rstrip() + "\n\n" + "\n".join(block) + "\n"

    text = strip_block(text, BIND_START, BIND_END)
    bind = [
        BIND_START,
        f'hl.bind("SUPER + D", hl.dsp.exec_cmd("{command.rsplit(" --hidden", 1)[0]} --open"))',
        f'hl.bind("SUPER + SHIFT + D", hl.dsp.exec_cmd("{command.rsplit(" --hidden", 1)[0]} --settings"))',
        BIND_END,
    ]
    text = text.rstrip() + "\n\n" + "\n".join(bind) + "\n"

    text = strip_block(text, RULE_START, RULE_END)
    rule = [
        RULE_START,
        "hl.window_rule({",
        '    name = "runecast-overlay",',
        '    match = { class = "^(runecast)$", title = "^RuneCast$" },',
        "    float = true,",
        "    no_blur = true,",
        "})",
        RULE_END,
    ]
    text = text.rstrip() + "\n\n" + "\n".join(rule) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def enable_conf(path: Path) -> None:
    backup = path.with_suffix(".conf.runecast.bak")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    text = strip_block(text, CONF_START, CONF_END)
    text = strip_block(text, CONF_BIND_START, CONF_BIND_END)
    text = strip_block(text, CONF_RULE_START, CONF_RULE_END)
    block = (
        f"{CONF_START}\n"
        f"exec-once = \"{RUN_SH}\" --hidden\n"
        f"{CONF_END}\n\n"
        f"{CONF_BIND_START}\n"
        f"bind = SUPER, D, exec, \"{RUN_SH}\" --open\n"
        f"bind = SUPER SHIFT, D, exec, \"{RUN_SH}\" --settings\n"
        f"{CONF_BIND_END}\n\n"
        f"{CONF_RULE_START}\n"
        f"windowrulev2 = float,class:^(runecast)$,title:^RuneCast$\n"
        f"windowrulev2 = noblur,class:^(runecast)$,title:^RuneCast$\n"
        f"{CONF_RULE_END}\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n" + block, encoding="utf-8")


def enable_xdg() -> None:
    XDG.parent.mkdir(parents=True, exist_ok=True)
    XDG.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=RuneCast\n"
        "Comment=Runes on the desktop\n"
        f'Exec="{RUN_SH}" --hidden\n'
        f"Icon={PROJECT / 'assets/icon.png'}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n",
        encoding="utf-8",
    )


def enable() -> None:
    if LUA.exists():
        enable_lua(LUA)
        print(f"Автозапуск добавлен в {LUA}")
    elif CONF.exists():
        enable_conf(CONF)
        print(f"Автозапуск добавлен в {CONF}")
    else:
        enable_xdg()
        print(f"Автозапуск добавлен в {XDG}")


def disable() -> None:
    changed = False
    for path, start, end in ((LUA, START, END), (CONF, CONF_START, CONF_END)):
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        if (start in text or BIND_START in text or CONF_BIND_START in text
                or RULE_START in text or CONF_RULE_START in text):
            text = strip_block(text, start, end)
            text = strip_block(text, BIND_START, BIND_END)
            text = strip_block(text, CONF_BIND_START, CONF_BIND_END)
            text = strip_block(text, RULE_START, RULE_END)
            text = strip_block(text, CONF_RULE_START, CONF_RULE_END)
            path.write_text(text, encoding="utf-8")
            changed = True
            print(f"Автозапуск и Win+D удалены из {path}")
    if XDG.exists():
        XDG.unlink()
        changed = True
        print(f"Удалён {XDG}")
    if not changed:
        print("Автозапуск RuneCast не был включён.")


def status() -> None:
    active = False
    if LUA.exists() and START in LUA.read_text(encoding="utf-8"):
        print(f"Автозапуск и Win+D включены: {LUA}")
        active = True
    elif CONF.exists() and CONF_START in CONF.read_text(encoding="utf-8"):
        print(f"Автозапуск и Win+D включены: {CONF}")
        active = True
    elif XDG.exists():
        print(f"Автозапуск включён: {XDG}")
        active = True
    if not active:
        print("Автозапуск выключен.")


def main() -> int:
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if not RUN_SH.exists():
        print(f"Не найден {RUN_SH}", file=sys.stderr)
        return 1
    if action == "enable":
        enable()
    elif action == "disable":
        disable()
    elif action == "status":
        status()
    else:
        print("usage: autostart_linux.py enable|disable|status", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
