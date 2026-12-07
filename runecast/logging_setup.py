"""File + console logging that works under pythonw (no stderr)."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from .config import config_dir


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if getattr(root, "_runecast_configured", False):
        return
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s  %(levelname)-7s %(name)s: %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")

    try:
        folder = config_dir()
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(folder / "runecast.log", maxBytes=1_000_000,
                                      backupCount=3, encoding="utf-8")
        handler.setFormatter(fmt)
        root.addHandler(handler)
    except Exception:  # noqa: BLE001
        pass

    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        root.addHandler(console)

    root._runecast_configured = True  # type: ignore[attr-defined]
    logging.getLogger("PIL").setLevel(logging.WARNING)
