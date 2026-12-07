#!/usr/bin/env python3
"""Install the packed RuneCast extension into a running Firefox as a
temporary add-on, using Marionette.

Release builds of Firefox require extensions to be signed before they can be
installed permanently.  Temporary add-ons are the supported exception: they
live until Firefox exits.  The firefox-rune launcher calls this helper every
time it starts a fresh Firefox process, so the new-tab page is always ready.

Only stdlib modules are used, and the Marionette port is bound to localhost.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path

DEFAULT_PORT = 2828
DEFAULT_TIMEOUT = 45.0


def log_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) / "RuneCast" if base else Path.home() / ".config" / "RuneCast"
    return root / "firefox-launcher.log"


def log(message: str) -> None:
    try:
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp} {message}\n")
    except OSError:
        pass


def read_frame(sock: socket.socket) -> object:
    digits = b""
    while len(digits) < 10:
        char = sock.recv(1)
        if not char:
            raise ConnectionError("Marionette closed the connection")
        if char == b":":
            break
        digits += char
    if not digits:
        raise ConnectionError("empty Marionette frame")
    length = int(digits)
    body = b""
    while len(body) < length:
        chunk = sock.recv(length - len(body))
        if not chunk:
            raise ConnectionError("truncated Marionette frame")
        body += chunk
    return json.loads(body.decode("utf-8"))


def write_frame(sock: socket.socket, payload: object) -> None:
    data = json.dumps(payload).encode("utf-8")
    sock.sendall(str(len(data)).encode("ascii") + b":" + data)


def call(sock: socket.socket, message_id: int, command: str, params: dict) -> dict:
    write_frame(sock, [0, message_id, command, params])
    response = read_frame(sock)
    if not isinstance(response, list) or len(response) < 4:
        raise RuntimeError(f"unexpected Marionette response: {response!r}")
    error, value = response[2], response[3]
    if error:
        raise RuntimeError(f"{command}: {error}")
    return value if isinstance(value, dict) else {"value": value}


def connect(port: int, timeout: float) -> socket.socket:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            sock = socket.create_connection(("127.0.0.1", port), timeout=3)
            sock.settimeout(30)
            return sock
        except OSError as exc:
            last_error = exc
            time.sleep(0.25)
    raise TimeoutError(f"Marionette did not open port {port}: {last_error}")


def install(xpi: Path, port: int, timeout: float) -> None:
    xpi = xpi.expanduser().resolve()
    if not xpi.exists():
        raise FileNotFoundError(xpi)

    sock = connect(port, timeout)
    try:
        hello = read_frame(sock)
        log(f"connected: {hello!r}")

        call(sock, 1, "WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        try:
            result = call(
                sock,
                2,
                "Addon:Install",
                {"path": str(xpi), "temporary": True},
            )
            log(f"installed: {result!r}")
        finally:
            # End the automation session right away.  The browser keeps
            # running; this just removes the WebDriver session.
            try:
                call(sock, 3, "WebDriver:DeleteSession", {})
            except Exception as exc:  # noqa: BLE001
                log(f"delete session failed: {exc}")
    finally:
        sock.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--xpi",
        type=Path,
        default=Path(__file__).resolve().with_name("runecast_firefox.xpi"),
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    args = parser.parse_args()

    try:
        install(args.xpi, args.port, args.timeout)
        return 0
    except Exception as exc:  # noqa: BLE001
        log(f"install failed: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
