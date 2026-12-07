"""Launching the program attached to a rune (Linux)."""

from __future__ import annotations

import logging
import os
import subprocess
import webbrowser
from pathlib import Path

from .config import Rune, split_args

log = logging.getLogger(__name__)


def _expand(value: str) -> str:
    return os.path.expandvars(os.path.expanduser(value.strip()))


def launch_rune(rune: Rune) -> None:
    target = _expand(rune.target)
    if not target:
        raise RuntimeError("Не указана программа")

    args = [_expand(a) for a in split_args(rune.args)]
    workdir = _expand(rune.workdir) if rune.workdir.strip() else None
    if workdir and not Path(workdir).is_dir():
        workdir = None

    if target.lower().startswith(("http://", "https://", "mailto:")):
        if not webbrowser.open(target):
            raise RuntimeError("Не удалось открыть ссылку")
        return

    path = Path(target)
    if path.suffix.lower() == ".desktop":
        try:
            subprocess.Popen(["gio", "launch", target], cwd=workdir, close_fds=True)
            return
        except OSError:
            pass

    # An explicit path (contains '/') is handled as a file. A bare word is a
    # command. With no separate args, commands go through sh -l so pipes, env
    # vars, && and other normal shell syntax work.
    is_path = "/" in target
    if is_path and path.exists():
        if not os.access(target, os.X_OK):
            try:
                subprocess.Popen(["xdg-open", target], cwd=workdir, close_fds=True)
                return
            except OSError:
                pass
        try:
            subprocess.Popen([target, *args], cwd=workdir, close_fds=True)
            return
        except OSError as exc:
            raise RuntimeError(f"Не удалось запустить: {exc}") from exc

    try:
        if not args:
            subprocess.Popen(["/bin/sh", "-lc", target], cwd=workdir, close_fds=True)
        else:
            subprocess.Popen([target, *args], cwd=workdir, close_fds=True)
    except OSError as exc:
        raise RuntimeError(f"Не удалось запустить: {exc}") from exc
