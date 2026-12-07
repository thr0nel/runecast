"""Small Hyprland IPC helpers used to float/centre RuneCast's own windows.

Hyprland is tiling by default; a parentless settings window would otherwise be
forced into a tile. We ask the compositor (via its Lua IPC) to float and place
only our own class, and only when the active window is the window we just
showed.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from typing import Optional

log = logging.getLogger(__name__)


def available() -> bool:
    return (shutil.which("hyprctl") is not None
            and bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")))


def _run(args: list[str], timeout: float = 1.2) -> Optional[subprocess.CompletedProcess]:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def active_window() -> Optional[dict]:
    if not available():
        return None
    result = _run(["hyprctl", "activewindow", "-j"])
    if result is None or result.returncode != 0:
        return None
    try:
        data = json.loads(result.stdout)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def dispatch(expression: str) -> bool:
    if not available():
        return False
    result = _run(["hyprctl", "dispatch", expression])
    return bool(result is not None and result.returncode == 0)


def float_active() -> bool:
    return dispatch('hl.dsp.window.float({ action = "enable" })')


def resize_active(width: int, height: int) -> bool:
    return dispatch(
        f'hl.dsp.window.resize({{ x = {int(width)}, y = {int(height)}, '
        f'relative = false }})'
    )


def move_active(x: int, y: int) -> bool:
    return dispatch(
        f'hl.dsp.window.move({{ x = {int(x)}, y = {int(y)}, relative = false }})'
    )


def active_is_runecast() -> bool:
    info = active_window()
    if not info:
        return False
    try:
        return info.get("class") == "runecast" and int(info.get("fullscreen", 0)) == 0
    except (TypeError, ValueError):
        return False


def safe_special(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", (name or "").strip())[:40]


def active_workspace_name() -> str:
    """Name of the workspace the focused monitor is currently showing."""
    data = _json("activeworkspace")
    if not isinstance(data, dict):
        return ""
    return str(data.get("name") or "")


def workspace_for_monitor(monitor: str) -> str:
    """Workspace currently shown on a specific monitor (by Hyprland name)."""
    if not monitor:
        return ""
    monitors = _json("monitors")
    if not isinstance(monitors, list):
        return ""
    for info in monitors:
        if info.get("name") != monitor:
            continue
        workspace = info.get("activeWorkspace") or {}
        return str(workspace.get("name") or "")
    return ""


def overlay_window() -> Optional[dict]:
    """The mapped RuneCast drawing surface (not the settings dialog)."""
    clients = _json("clients")
    if not isinstance(clients, list):
        return None
    for client in clients:
        if (client.get("class") == "runecast"
                and client.get("title") == "RuneCast"
                and client.get("mapped", True)):
            return client
    return None


def _overlay_selector() -> str:
    info = overlay_window()
    address = str(info.get("address") or "") if info else ""
    return f"address:{address}" if address else ""


def _overlay_call(method: str, args: str = "") -> bool:
    """Call a Hyprland Lua dispatcher targeted at the overlay window."""
    selector = _overlay_selector()
    if not selector:
        return False
    sep = ", " if args.strip() else ""
    return dispatch(
        f'hl.dsp.{method}({{ {args}{sep}window = hl.get_window("{selector}") }})'
    )


def focus_overlay() -> bool:
    return _overlay_call("focus")


def float_overlay() -> bool:
    return _overlay_call("window.float", 'action = "enable"')


def resize_overlay(width: int, height: int) -> bool:
    return _overlay_call(
        "window.resize",
        f"x = {int(width)}, y = {int(height)}, relative = false",
    )


def move_overlay(x: int, y: int) -> bool:
    return _overlay_call(
        "window.move",
        f"x = {int(x)}, y = {int(y)}, relative = false",
    )


def move_overlay_to_workspace(workspace: str) -> bool:
    name = str(workspace or "").replace('"', "")
    if not name:
        return False
    return _overlay_call(
        "window.move", f'workspace = "{name}", silent = true'
    )


def move_overlay_to_special(name: str) -> bool:
    name = safe_special(name)
    if not name:
        return False
    return _overlay_call(
        "window.move", f'workspace = "special:{name}", silent = true'
    )


def unfullscreen_overlay() -> bool:
    return _overlay_call("window.fullscreen", 'action = "unset"')


def _json(command: str):
    if not available():
        return None
    result = _run(["hyprctl", command, "-j"])
    if result is None or result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout)
    except (TypeError, ValueError):
        return None


def special_visible(name: str) -> bool:
    name = safe_special(name)
    if not name:
        return False
    monitors = _json("monitors")
    if not isinstance(monitors, list):
        return False
    target = f"special:{name}"
    for monitor in monitors:
        special = monitor.get("specialWorkspace") or {}
        if special.get("name") in (target, name):
            return True
    return False


def move_active_to_special(name: str) -> bool:
    name = safe_special(name)
    if not name:
        return False
    return dispatch(
        f'hl.dsp.window.move({{ workspace = "special:{name}", silent = true }})'
    )


def toggle_special(name: str) -> bool:
    name = safe_special(name)
    if not name:
        return False
    return dispatch(f'hl.dsp.workspace.toggle_special("{name}")')


def active_is_overlay() -> bool:
    info = active_window()
    if not info:
        return False
    return (info.get("class") == "runecast"
            and info.get("title") == "RuneCast")
