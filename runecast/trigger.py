"""Tiny IPC client used by the Hyprland bind (no widgets imported)."""

from __future__ import annotations

import sys

from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket

SINGLE_INSTANCE_NAME = "RuneCast.SingleInstance"


def send(action: str, timeout_ms: int = 450) -> bool:
    QCoreApplication.instance() or QCoreApplication([])
    socket = QLocalSocket()
    socket.connectToServer(SINGLE_INSTANCE_NAME)
    if not socket.waitForConnected(timeout_ms):
        return False
    socket.write((action + "\n").encode("utf-8"))
    if not socket.waitForBytesWritten(timeout_ms):
        socket.disconnectFromServer()
        return False
    socket.disconnectFromServer()
    return True


def trigger_cli(argv: list[str]) -> int:
    try:
        index = argv.index("--trigger")
        action = argv[index + 1] if index + 1 < len(argv) else "open"
    except ValueError:
        action = "open"
    return 0 if send(action) else 1


if __name__ == "__main__":
    raise SystemExit(trigger_cli(sys.argv))
