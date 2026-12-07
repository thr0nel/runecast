"""Application wiring for RuneCast (Linux/Wayland)."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import hyprland, launcher, render, theme
from .config import ConfigStore
from .overlay import OverlayWindow
from .settings_ui import SettingsWindow

log = logging.getLogger(__name__)

SINGLE_INSTANCE_NAME = "RuneCast.SingleInstance"


def _assets_dir() -> Path:
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return Path(frozen) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


class RuneCastApp(QObject):
    def __init__(self, app: QApplication, store: ConfigStore, *,
                 hidden: bool = False, open_on_start: bool = False) -> None:
        super().__init__()
        self.app = app
        self.store = store
        self.config = store.config
        self.overlay = OverlayWindow(self.config)
        self.settings = SettingsWindow(store)
        self._paused = False
        self._hidden = hidden
        self._open_on_start = open_on_start
        self._first_run = store.first_run
        self._tray: Optional[QSystemTrayIcon] = None
        self._tray_menu: Optional[QMenu] = None
        self._pause_action = None
        self._special_name = ""
        self._special_opened = False

        self._server = QLocalServer(self)
        QLocalServer.removeServer(SINGLE_INSTANCE_NAME)
        if self._server.listen(SINGLE_INSTANCE_NAME):
            self._server.newConnection.connect(self._on_ipc_connection)
        else:
            log.warning("Could not start single-instance server")

        self._build_tray()
        self._connect()

        if self._first_run:
            self.store.save()

        if self._first_run and not hidden:
            QTimer.singleShot(200, self.settings.show_and_raise)
            QTimer.singleShot(700, self._welcome)
        elif not hidden and not open_on_start and (
                not self._tray or not QSystemTrayIcon.isSystemTrayAvailable()):
            QTimer.singleShot(200, self.settings.show_and_raise)

        if open_on_start:
            QTimer.singleShot(120, self.open_overlay)

    # ------------------------------------------------------------------ setup

    def _build_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.info("System tray is not available")
            return
        tray = QSystemTrayIcon(render.make_icon(), self)
        tray.setToolTip("RuneCast · руны на рабочем столе")
        menu = QMenu()
        menu.addAction("Открыть настройки").triggered.connect(self.show_settings)
        self._pause_action = menu.addAction("Пауза")
        self._pause_action.setCheckable(True)
        self._pause_action.toggled.connect(self.set_paused)
        menu.addSeparator()
        menu.addAction("Выход").triggered.connect(self.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray
        self._tray_menu = menu

    def _connect(self) -> None:
        self.overlay.finished.connect(self._on_rune_finished)
        self.overlay.closed.connect(self._on_overlay_closed)
        self.settings.config_changed.connect(self.apply_config)
        self.settings.quit_requested.connect(self.quit)
        self.settings.notify.connect(self._notify)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_settings()

    def _welcome(self) -> None:
        self._notify(
            "RuneCast готов",
            "Win+D — сетка поверх окон. Зажмите ЛКМ и ведите по точкам, отпустите — "
            "руна применится, сетка не закроется. Esc — закрыть. "
            "Win+Shift+D — настройки.",
            "info",
            duration=7.0,
        )

    # --------------------------------------------------------------- settings

    def apply_config(self) -> None:
        self.overlay.apply_config(self.store.config)

    def show_settings(self) -> None:
        if QApplication.activeModalWidget() is not None:
            return
        self.settings.show_and_raise()

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)
        if self._paused:
            self.overlay.cancel()
        if self._pause_action is not None:
            self._pause_action.blockSignals(True)
            self._pause_action.setChecked(self._paused)
            self._pause_action.blockSignals(False)
        if self._tray is not None:
            self._tray.setToolTip(
                "RuneCast · на паузе" if self._paused else "RuneCast · руны на рабочем столе"
            )
        self._notify(
            "Пауза" if self._paused else "Руны снова активны",
            "Win+D отключён" if self._paused else "Win+D — открыть сетку",
            "info",
        )

    # ------------------------------------------------------------------ runes

    def open_overlay(self) -> None:
        if self._paused:
            self._notify("RuneCast на паузе", "Снимите паузу в трее", "info")
            return
        if self.overlay.is_active:
            # The grid now closes only on Esc; Win+D just brings it back.
            self._focus_overlay()
            return
        if not self.config.runes:
            self.show_settings()
            self._notify(
                "Добавьте первую руну",
                "Нарисуйте рисунок и привяжите к нему программу",
                "info",
                duration=4.0,
            )
            return
        pos = QCursor.pos()
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        workspace = ""
        if hyprland.available():
            monitor = screen.name() if screen is not None else ""
            workspace = (hyprland.workspace_for_monitor(monitor)
                         or hyprland.active_workspace_name())
        if not self.overlay.show_grid(screen, pos):
            log.warning("Could not open the rune overlay")
            return
        name = hyprland.safe_special(self.config.special_workspace)
        if name:
            self._special_name = name
            self._special_opened = False
            QTimer.singleShot(120, lambda: self._place_special(name))
        else:
            QTimer.singleShot(80, lambda: self._place_on_workspace(workspace))

    def _place_on_workspace(self, workspace: str, attempt: int = 0) -> None:
        """Keep the floating overlay on the workspace that was active on open."""
        if not self.overlay.is_active or not hyprland.available():
            return
        info = hyprland.overlay_window()
        if info is None:
            if attempt < 12:
                QTimer.singleShot(
                    70, lambda: self._place_on_workspace(workspace, attempt + 1)
                )
            return
        if workspace:
            current = str((info.get("workspace") or {}).get("name") or "")
            if current != workspace:
                hyprland.move_overlay_to_workspace(workspace)
        self._focus_overlay()

    def _place_special(self, name: str, attempt: int = 0) -> None:
        """Move the overlay to a Hyprland special workspace and reveal it."""
        if not self.overlay.is_active or not hyprland.available():
            return
        info = hyprland.overlay_window()
        if info is None:
            if attempt < 8:
                QTimer.singleShot(90, lambda: self._place_special(name, attempt + 1))
            return
        was_visible = hyprland.special_visible(name)
        self._special_opened = not was_visible
        hyprland.move_overlay_to_special(name)
        QTimer.singleShot(220, lambda: self._ensure_special(name))

    def _ensure_special(self, name: str) -> None:
        if not self.overlay.is_active:
            return
        if not hyprland.special_visible(name):
            hyprland.toggle_special(name)
            QTimer.singleShot(260, lambda: self._verify_special(name))
        else:
            self._focus_overlay()

    def _verify_special(self, name: str) -> None:
        if not self.overlay.is_active:
            return
        if not hyprland.special_visible(name):
            # One compositor toggle can land during the workspace animation.
            hyprland.toggle_special(name)
        QTimer.singleShot(220, self._focus_overlay)

    def _focus_overlay(self) -> None:
        if not self.overlay.is_active:
            return
        if hyprland.available():
            hyprland.focus_overlay()
        self.overlay.raise_()
        self.overlay.activateWindow()

    def _on_overlay_closed(self) -> None:
        name = self._special_name
        opened = self._special_opened
        self._special_name = ""
        self._special_opened = False
        if opened and name and hyprland.available() and hyprland.special_visible(name):
            hyprland.toggle_special(name)

    def _on_rune_finished(self, points) -> None:
        log.info("Rune pattern: %s", points)
        rune = self.config.match(points)
        if rune is None:
            self.overlay.set_result("error")
            self._notify(
                "Руна не распознана",
                "Win+Shift+D — открыть настройки и добавить рисунок",
                "error",
                duration=3.0,
            )
            return
        try:
            launcher.launch_rune(rune)
        except Exception as exc:  # noqa: BLE001
            log.exception("Could not launch rune %s", rune.name)
            self.overlay.set_result("error")
            self._notify("Не удалось запустить", str(exc), "error", duration=4.0)
            return
        self.overlay.set_result("ok")
        self._notify(f"Запускаю · {rune.name}", rune.target, "ok", duration=2.0)

    # ------------------------------------------------------------------- misc

    def _notify(self, title: str, subtitle: str, kind: str,
                duration: float = 0.0) -> None:
        if shutil.which("notify-send") is None:
            log.info("notify-send missing: %s / %s", title, subtitle)
            return
        timeout = int((duration or (3.8 if kind == "error" else 2.4)) * 1000)
        command = ["notify-send", "-a", "RuneCast", "-t", str(timeout)]
        if kind == "error":
            command += ["-u", "critical"]
        icon = _assets_dir() / "icon.png"
        if icon.exists():
            command += ["-i", str(icon)]
        command += [title, subtitle or ""]
        try:
            subprocess.Popen(command, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError:
            log.exception("notify-send failed")

    def _on_ipc_connection(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            if socket is None:
                continue
            socket.readyRead.connect(lambda s=socket: self._read_ipc(s))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._read_ipc(socket)

    def _read_ipc(self, socket: QLocalSocket) -> None:
        data = bytes(socket.readAll()).decode("utf-8", "ignore")
        for line in data.splitlines():
            action = line.strip()
            if action in ("open", "toggle"):
                self.open_overlay()
            elif action in ("show", "settings"):
                self.show_settings()
            elif action == "cancel":
                self.overlay.cancel()
            elif action == "pause":
                self.set_paused(not self._paused)
            elif action == "quit":
                self.quit()
            elif action == "ping":
                pass
        socket.disconnectFromServer()

    def quit(self) -> None:
        log.info("Quitting RuneCast")
        try:
            self.overlay.cancel()
            self.store.save()
            if self._tray is not None:
                self._tray.hide()
            self._server.close()
        finally:
            self.app.quit()


def _install_exception_hooks(app: RuneCastApp) -> None:
    def hook(exc_type, exc, tb):  # type: ignore[no-untyped-def]
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.error("Unhandled exception", exc_info=(exc_type, exc, tb))
        try:
            app._notify("Ошибка RuneCast", str(exc)[:140], "error", duration=5.0)
        except Exception:  # noqa: BLE001
            pass

    sys.excepthook = hook


def _acquire_single_instance(action: str) -> bool:
    """Return True when this process should continue."""
    socket = QLocalSocket()
    socket.connectToServer(SINGLE_INSTANCE_NAME)
    if socket.waitForConnected(250):
        socket.write((action + "\n").encode("utf-8"))
        socket.waitForBytesWritten(400)
        socket.disconnectFromServer()
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    from .logging_setup import setup_logging

    setup_logging()

    if "--version" in argv:
        print("RuneCast 2.0")
        return 0

    open_on_start = "--open" in argv
    want_settings = "--settings" in argv
    hidden = "--hidden" in argv or open_on_start
    action = "open" if open_on_start else ("show" if not hidden else "ping")

    app = QApplication(argv)
    app.setApplicationName("RuneCast")
    app.setApplicationDisplayName("RuneCast")
    app.setOrganizationName("RuneCast")
    app.setDesktopFileName("runecast")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setWindowIcon(render.make_icon())
    check_icon = _assets_dir() / "check.svg"
    app.setStyleSheet(theme.qss(str(check_icon) if check_icon.exists() else ""))

    if not _acquire_single_instance(action):
        return 0

    store = ConfigStore()
    store.load()

    try:
        runecast = RuneCastApp(app, store, hidden=hidden, open_on_start=open_on_start)
    except Exception as exc:  # noqa: BLE001
        log.exception("Could not start RuneCast")
        QMessageBox.critical(None, "RuneCast",
                             f"Не удалось запустить RuneCast:\n{exc}")
        return 1
    _install_exception_hooks(runecast)

    if want_settings:
        QTimer.singleShot(50, runecast.show_settings)

    return app.exec()
