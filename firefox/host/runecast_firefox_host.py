#!/usr/bin/env python3
"""Native messaging bridge between the RuneCast Firefox extension and RuneCast.

The extension sends JSON messages over stdin/stdout using Firefox's native
messaging framing.  Only commands from a fixed allow-list are accepted:

    {"cmd": "list"}              -> runes from ~/.config/RuneCast/config.json
    {"cmd": "ping"}              -> liveness / config path
    {"cmd": "run", "id": "..."}  -> launch the command attached to that rune

The page never sends a command line: it sends a rune id, and the target is
looked up in the RuneCast config.  This keeps the native host from becoming a
generic command executor for web content.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import struct
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any

APP_NAME = "runecast_firefox"
HOST_VERSION = "1.0.0"
MAX_RESPONSE = 900 * 1024  # Firefox rejects native messages above 1 MiB.

# Native messaging uses the platform's native byte order for the length prefix.
_LENGTH_PREFIX = "<I" if sys.byteorder == "little" else ">I"


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / "RuneCast"
    return Path.home() / ".config" / "RuneCast"


def config_path() -> Path:
    override = os.environ.get("RUNECAST_CONFIG")
    if override:
        return Path(override).expanduser()
    return config_dir() / "config.json"


def log_dir() -> Path:
    override = os.environ.get("RUNECAST_LOG_DIR")
    if override:
        return Path(override).expanduser()
    return config_dir()


def log(message: str) -> None:
    """Append diagnostics to a log file; stdout is reserved for the protocol."""
    try:
        directory = log_dir()
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "firefox-host.log"
        if path.exists() and path.stat().st_size > 256 * 1024:
            path.replace(path.with_suffix(".log.old"))
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp} {message}\n")
    except OSError:
        pass


def read_message() -> dict[str, Any] | None:
    header = sys.stdin.buffer.read(4)
    if len(header) < 4:
        return None
    length = struct.unpack(_LENGTH_PREFIX, header)[0]
    if length <= 0 or length > 16 * 1024 * 1024:
        raise ValueError("bad native message length")
    body = sys.stdin.buffer.read(length)
    while len(body) < length:
        chunk = sys.stdin.buffer.read(length - len(body))
        if not chunk:
            raise ValueError("truncated native message")
        body += chunk
    value = json.loads(body.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("native message must be an object")
    return value


def write_message(payload: dict[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_RESPONSE:
        data = json.dumps(
            {"ok": False, "error": "Слишком много рун для ответа моста"},
            ensure_ascii=False,
        ).encode("utf-8")
    sys.stdout.buffer.write(struct.pack(_LENGTH_PREFIX, len(data)))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def normalize_points(points: Any) -> list[list[int]]:
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError("у руны меньше двух точек")
    clean: list[list[int]] = []
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("неверная точка руны")
        clean.append([int(point[0]), int(point[1])])
    oq, orr = clean[0]
    return [[q - oq, r - orr] for q, r in clean]


def load_config() -> tuple[list[dict[str, Any]], dict[str, Any], Path]:
    path = config_path()
    if not path.exists():
        # RuneCast uses an upper-case directory, but accept the lower-case
        # spelling as a convenience for older/manual installs.
        alt = path.parent.parent / "runecast" / "config.json"
        if alt.exists():
            path = alt
    if not path.exists():
        return [], {}, path

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"не удалось прочитать {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise RuntimeError("корень config.json должен быть объектом")

    runes: list[dict[str, Any]] = []
    seen: set[tuple[tuple[int, int], ...]] = set()

    for item in raw.get("runes") or []:
        if not isinstance(item, dict):
            continue
        try:
            points = normalize_points(item.get("points"))
        except (TypeError, ValueError):
            continue
        key = tuple((q, r) for q, r in points)
        if key in seen:
            continue
        seen.add(key)
        runes.append(
            {
                "id": str(item.get("id") or ""),
                "name": str(item.get("name") or "Без названия")[:64],
                "points": points,
                "target": str(item.get("target") or ""),
                "args": str(item.get("args") or ""),
                "workdir": str(item.get("workdir") or ""),
            }
        )

    settings = {
        "full_grid": bool(raw.get("full_grid", True)),
        "grid_density": float(raw.get("grid_density", 1.0) or 1.0),
        "veil": float(raw.get("veil", 0.0) or 0.0),
    }
    return runes, settings, path


def expand(value: str) -> str:
    return os.path.expandvars(os.path.expanduser(value.strip()))


def split_args(raw: str) -> list[str]:
    raw = (raw or "").strip()
    if not raw:
        return []
    try:
        return shlex.split(raw)
    except ValueError:
        return raw.split()


def _spawn(argv: list[str], workdir: str | None) -> None:
    subprocess.Popen(
        argv,
        cwd=workdir,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=True,
    )


def launch_rune(rune: dict[str, Any]) -> None:
    target = expand(rune.get("target", ""))
    if not target:
        raise RuntimeError("Не указана программа")

    args = [expand(arg) for arg in split_args(rune.get("args", ""))]
    workdir_value = expand(rune.get("workdir", ""))
    workdir = workdir_value if workdir_value and Path(workdir_value).is_dir() else None

    if target.lower().startswith(("http://", "https://", "mailto:")):
        opener = shutil.which("xdg-open")
        if opener:
            _spawn([opener, target], workdir)
        else:
            import webbrowser

            if not webbrowser.open(target):
                raise RuntimeError("Не удалось открыть ссылку")
        return

    path = Path(target)
    if path.suffix.lower() == ".desktop":
        gio = shutil.which("gio")
        if gio:
            try:
                _spawn([gio, "launch", target], workdir)
                return
            except OSError:
                pass

    is_path = "/" in target
    if is_path and path.exists():
        if not os.access(target, os.X_OK):
            opener = shutil.which("xdg-open")
            if opener:
                _spawn([opener, target], workdir)
                return
        try:
            _spawn([target, *args], workdir)
            return
        except OSError as exc:
            raise RuntimeError(f"Не удалось запустить: {exc}") from exc

    try:
        if not args:
            _spawn(["/bin/sh", "-lc", target], workdir)
        else:
            _spawn([target, *args], workdir)
    except OSError as exc:
        raise RuntimeError(f"Не удалось запустить: {exc}") from exc


def handle(message: dict[str, Any]) -> dict[str, Any]:
    command = str(message.get("cmd") or "")

    if command == "ping":
        runes, _settings, path = load_config()
        return {
            "ok": True,
            "version": HOST_VERSION,
            "config": str(path),
            "runes": len(runes),
        }

    if command == "list":
        runes, settings, path = load_config()
        return {
            "ok": True,
            "runes": runes,
            "settings": settings,
            "config": str(path),
        }

    if command == "run":
        rune_id = str(message.get("id") or "")
        if not rune_id:
            raise RuntimeError("Не указан id руны")
        runes, _settings, _path = load_config()
        for rune in runes:
            if rune["id"] == rune_id:
                launch_rune(rune)
                log(f"run ok: {rune['name']!r}")
                return {"ok": True, "id": rune_id, "name": rune["name"]}
        raise RuntimeError("Руна не найдена в конфиге RuneCast")

    raise RuntimeError(f"Неизвестная команда: {command or '(пусто)'}")


def main() -> int:
    try:
        message = read_message()
        if message is None:
            return 0
        try:
            response = handle(message)
        except Exception as exc:  # noqa: BLE001
            log(f"error: {exc}")
            log(traceback.format_exc())
            response = {"ok": False, "error": str(exc)}
        write_message(response)
        return 0
    except Exception as exc:  # noqa: BLE001
        log(f"fatal: {exc}")
        log(traceback.format_exc())
        try:
            write_message({"ok": False, "error": f"Мост RuneCast: {exc}"})
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
