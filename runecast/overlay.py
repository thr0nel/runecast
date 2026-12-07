"""Monitor-sized, interactive rune surface (Wayland/Linux).

Win+D (via a Hyprland bind) asks the running RuneCast instance to show this
surface. It is a transparent floating window, not fullscreen: Hyprland keeps
drawing the windows underneath, so they stay visible through the grid. Draw
with the left mouse button: press starts the rune, releasing applies it. The
grid stays open and keeps every drawn rune visible until Esc closes it; right
click only cancels the stroke in progress.
"""

from __future__ import annotations

import time
from math import hypot

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QPainter,
    QPixmap,
    QRadialGradient,
    QScreen,
)
from PySide6.QtWidgets import QWidget

from . import hyprland, patterns, render, theme
from .config import AppConfig

_FLAGS = (
    Qt.Window
    | Qt.FramelessWindowHint
    | Qt.WindowStaysOnTopHint
    | Qt.NoDropShadowWindowHint
)


class OverlayWindow(QWidget):
    """The Hex-Casting-style drawing surface."""

    finished = Signal(object)  # list[[q, r], ...] on left-button release
    closed = Signal()

    def __init__(self, config: AppConfig) -> None:
        super().__init__(None)
        self.setWindowFlags(_FLAGS)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setWindowTitle("RuneCast")

        self._config = config
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._clock = time.monotonic()
        self._screen: QScreen | None = None
        self._screen_geo = self.rect()
        self._local_rect = QRectF()
        self._hex = 64.0
        self._origin = (0.0, 0.0)
        self._builder: patterns.PatternBuilder | None = None
        self._drawing = False
        self._cursor_local = QPoint(0, 0)
        self._completed: list[dict] = []
        self._history_used: set[tuple[int, int]] = set()
        self._used: set[tuple[int, int]] = set()
        self._shown_at = 0.0
        self._alpha = 0.0
        self._active = False
        self._cache: QPixmap | None = None
        self._cache_key: tuple[int, int, float, bool, float] | None = None
        self._hypr_tries = 0
        self._hypr_timer = QTimer(self)
        self._hypr_timer.setSingleShot(True)
        self._hypr_timer.setInterval(60)
        self._hypr_timer.timeout.connect(self._hypr_try_float)

    # ------------------------------------------------------------------ api

    @property
    def is_active(self) -> bool:
        return self._active

    def apply_config(self, config: AppConfig) -> None:
        self._config = config
        self._cache_key = None

    def show_grid(self, screen: QScreen | None = None,
                  start_global: QPoint | None = None) -> bool:
        if self._active:
            return False
        global_pos = start_global if start_global is not None else QCursor.pos()
        screen = screen or QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        if screen is None:
            return False
        self._screen = screen
        self._screen_geo = screen.geometry()
        self._local_rect = QRectF(0, 0, self._screen_geo.width(), self._screen_geo.height())
        w = max(1.0, self._local_rect.width())
        h = max(1.0, self._local_rect.height())
        local = global_pos - self._screen_geo.topLeft()
        lx = render.clamp(float(local.x()), 0.0, w - 1.0)
        ly = render.clamp(float(local.y()), 0.0, h - 1.0)
        self._hex = render.hex_size_for(w, h, self._config.grid_density)
        self._origin = (w / 2.0, h / 2.0)
        self._cursor_local = QPoint(int(lx), int(ly))
        self._builder = None
        self._drawing = False
        self._completed = []
        self._history_used = set()
        self._used = set()
        self._active = True
        self._alpha = 0.0
        self._shown_at = time.monotonic()
        self._cache = None
        self._cache_key = None

        self.winId()
        handle = self.windowHandle()
        if handle is not None:
            handle.setScreen(screen)
        self.setGeometry(self._screen_geo)
        # Show a normal (not fullscreen) window on purpose. Hyprland skips
        # drawing the other windows on a workspace while a fullscreen client is
        # mapped, so a transparent fullscreen overlay would show only the
        # wallpaper. A floating, monitor-sized window keeps every window
        # underneath visible through the transparent background.
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.ActiveWindowFocusReason)
        self._hypr_tries = 0
        self._hypr_timer.start()
        self._timer.start()
        self.update()
        return True

    def _hypr_try_float(self) -> None:
        """Ask Hyprland to float and stretch the overlay over the monitor."""
        if not self._active:
            return
        if not hyprland.available():
            return
        info = hyprland.overlay_window()
        if info is None:
            if self._hypr_tries < 10:
                self._hypr_tries += 1
                self._hypr_timer.start()
            return
        if int(info.get("fullscreen", 0) or 0):
            hyprland.unfullscreen_overlay()
        hyprland.float_overlay()
        geo = self._screen_geo
        hyprland.resize_overlay(geo.width(), geo.height())
        hyprland.move_overlay(geo.x(), geo.y())
        self.setGeometry(geo)

    def set_result(self, kind: str) -> None:
        """kind: 'ok' | 'error'. Recolour the rune that was just applied."""
        if not self._active or not self._completed:
            return
        self._completed[-1]["kind"] = kind
        self.update()

    def cancel(self) -> None:
        was_active = self._active
        self._active = False
        self._builder = None
        self._drawing = False
        self._completed = []
        self._history_used = set()
        self._used = set()
        self._timer.stop()
        self._hypr_timer.stop()
        self.hide()
        self._cache = None
        if was_active:
            self.closed.emit()

    # ------------------------------------------------------------- events

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._active:
            event.accept()
            return
        if event.button() == Qt.RightButton:
            # Cancel only the stroke in progress; the grid stays open.
            if self._drawing:
                self._drawing = False
                self._builder = None
                self._used = set(self._history_used)
                self.update()
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            pos = event.position()
            start = patterns.px_to_coord(pos.x(), pos.y(), self._hex, *self._origin)
            self._builder = patterns.PatternBuilder(start, self._hex, self._origin)
            self._drawing = True
            self._used = set(self._history_used) | {start}
            self._cursor_local = QPoint(int(pos.x()), int(pos.y()))
            self.setFocus(Qt.MouseFocusReason)
            self.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._active:
            event.accept()
            return
        pos = event.position()
        self._cursor_local = QPoint(int(pos.x()), int(pos.y()))
        if self._drawing and self._builder is not None:
            if self._builder.feed(pos.x(), pos.y()):
                self._used = set(self._history_used) | set(self._builder.coords)
            self.update()
        else:
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if not self._active:
            event.accept()
            return
        if event.button() == Qt.LeftButton and self._drawing:
            self._drawing = False
            builder = self._builder
            self._builder = None
            if builder is None or builder.empty:
                self._used = set(self._history_used)
                self.update()
                event.accept()
                return
            coords = set(builder.coords)
            self._completed.append({
                "points": builder.screen_points(),
                "vertices": len(coords),
                "kind": "unresolved",
            })
            self._history_used |= coords
            self._used = set(self._history_used)
            self.update()
            self.finished.emit(builder.normalized())
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        if self._active:
            pos = event.position()
            self._cursor_local = QPoint(int(pos.x()), int(pos.y()))
            self.update()
        super().enterEvent(event)

    # ------------------------------------------------------------- internals

    def _tick(self) -> None:
        if not self._active:
            self._timer.stop()
            return
        now = time.monotonic()
        # The grid stays open until Esc; only fade in on the first frame.
        self._alpha = min(1.0, (now - self._shown_at) / 0.10)
        self.update()

    def _ensure_cache(self) -> None:
        dpr = max(1.0, self.devicePixelRatioF())
        key = (self.width(), self.height(), self._hex, self._config.full_grid, dpr)
        if self._cache is not None and self._cache_key == key:
            return
        pm = QPixmap(int(self.width() * dpr), int(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        render.paint_veil(p, self._local_rect, None, opacity=self._config.veil)
        render.paint_grid(
            p,
            self._local_rect,
            self._hex,
            self._origin,
            cursor=None,
            used=None,
            full_grid=self._config.full_grid,
            faint=1.0,
        )
        p.end()
        self._cache = pm
        self._cache_key = key

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._active:
            return
        self._ensure_cache()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform, True)
        p.setOpacity(render.clamp(self._alpha, 0.0, 1.0))
        if self._cache is not None:
            p.drawPixmap(0, 0, self._cache)

        halo = QRadialGradient(QPoint(self._cursor_local), self._hex * 4.2)
        halo.setColorAt(0.0, QColor(150, 95, 230, 20))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), halo)

        render.paint_grid(
            p,
            self._local_rect,
            self._hex,
            self._origin,
            cursor=self._cursor_local,
            used=self._used,
            full_grid=False,
            faint=1.0,
        )

        clock = time.monotonic() - self._clock
        for rune in self._completed:
            tail, head = render.palette_for(str(rune.get("kind") or "unresolved"))
            render.paint_rune(
                p, rune["points"], self._hex, tail, head,
                time=clock, alpha=1.0, wobble=0.55,
                node_count=int(rune.get("vertices", 0)),
            )
        if self._builder is not None:
            pts = self._builder.screen_points()
            local = (float(self._cursor_local.x()), float(self._cursor_local.y()))
            if hypot(local[0] - pts[-1][0], local[1] - pts[-1][1]) > 1.5:
                pts = [*pts, local]
            render.paint_rune(
                p, pts, self._hex, theme.WIP_TAIL, theme.WIP_HEAD,
                time=clock, alpha=1.0, wobble=1.0,
                node_count=len(self._builder.coords),
            )
        p.end()
