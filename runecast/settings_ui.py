"""Settings window, rune editor and the drawing canvas."""

from __future__ import annotations

import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import QPoint, QProcess, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import hyprland, launcher, patterns, render, theme
from .config import ConfigStore, Rune


def _hypr_try_float(widget: QWidget, title_word: str, width: int, height: int,
                    allow_modal: bool = False) -> bool:
    """Float + centre one of our windows through Hyprland's Lua IPC.

    Returns True when it is done (or irrelevant), False when the compositor has
    not focused our window yet and the caller should retry.
    """
    if not hyprland.available():
        return True
    if QApplication.platformName() == "offscreen":
        return True
    if not allow_modal and QApplication.activeModalWidget() is not None:
        return True
    info = hyprland.active_window() or {}
    title = str(info.get("title") or "")
    try:
        fullscreen = int(info.get("fullscreen", 0))
    except (TypeError, ValueError):
        fullscreen = 0
    if title_word not in title or fullscreen:
        return False

    hyprland.float_active()
    screen = widget.screen() or QGuiApplication.primaryScreen()
    if screen is not None:
        geo = screen.geometry()
        final_w = min(width, max(widget.minimumWidth(), geo.width() - 60))
        final_h = min(height, max(widget.minimumHeight(), geo.height() - 60))
        widget.resize(final_w, final_h)
        hyprland.resize_active(final_w, final_h)
        x = geo.x() + (geo.width() - final_w) // 2
        y = geo.y() + (geo.height() - final_h) // 2
        hyprland.move_active(x, y)
    return True


# --------------------------------------------------------------------- utils


def elide(text: str, font: QFont, width: int, mode: Qt.TextElideMode = Qt.ElideMiddle) -> str:
    return QFontMetrics(font).elidedText(text, mode, max(10, width))


def paint_dark_window(widget: QWidget) -> None:
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing, True)
    rect = QRectF(0.5, 0.5, widget.width() - 1.0, widget.height() - 1.0)
    path = QPainterPath()
    path.addRoundedRect(rect, 18, 18)
    p.setClipPath(path)
    p.fillRect(rect, QColor(theme.PANEL))
    grad = QRadialGradient(rect.width() * 0.18, 0, rect.width() * 0.9)
    grad.setColorAt(0.0, QColor(92, 56, 150, 60))
    grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(rect, grad)
    p.setClipping(False)
    p.setPen(QPen(QColor(theme.BORDER), 1))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.end()


def make_preview_pixmap(points: Iterable[Iterable[int]], size: int = 82) -> QPixmap:
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), 11, 11)
    p.setClipPath(path)
    p.fillRect(QRectF(0, 0, size, size), QColor("#0a0713"))
    grad = QRadialGradient(size * 0.5, size * 0.45, size * 0.7)
    grad.setColorAt(0.0, QColor(100, 60, 160, 40))
    grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(QRectF(0, 0, size, size), grad)
    render.paint_pattern_preview(p, points, QRectF(3, 3, size - 6, size - 6))
    p.setClipping(False)
    p.setPen(QPen(QColor(theme.BORDER_SOFT), 1))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.end()
    return pm


def _desktop_commands() -> list[tuple[str, str]]:
    """Human names and Exec commands from the XDG application menus."""
    folders: list[Path] = [Path.home() / ".local/share/applications"]
    for base in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":"):
        if base:
            folders.append(Path(base) / "applications")
    seen: set[str] = set()
    entries: list[tuple[str, str]] = []
    for folder in folders:
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.desktop")):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            name = ""
            exec_line = ""
            hidden = False
            terminal = False
            in_entry = False
            for raw in text.splitlines():
                line = raw.strip()
                if line.startswith("["):
                    in_entry = line == "[Desktop Entry]"
                    continue
                if not in_entry or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                if key == "Name" and not name:
                    name = value.strip()
                elif key == "Exec":
                    exec_line = value.strip()
                elif key in ("NoDisplay", "Hidden") and value.strip().lower() == "true":
                    hidden = True
                elif key == "Terminal" and value.strip().lower() == "true":
                    terminal = True
            if hidden or terminal or not name or not exec_line:
                continue
            command = re.sub(r"%[a-zA-Z]", "", exec_line).strip()
            if not command or command in seen:
                continue
            seen.add(command)
            entries.append((name, command))
    entries.sort(key=lambda item: item[0].casefold())
    return entries


class DragHeader(QWidget):
    """Header that drags the frameless window."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._press_global: QPoint | None = None
        self._press_window: QPoint | None = None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._press_global = event.globalPosition().toPoint()
            self._press_window = self.window().pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press_global is not None and event.buttons() & Qt.LeftButton:
            delta = event.globalPosition().toPoint() - self._press_global
            self.window().move(self._press_window + delta)  # type: ignore[operator]
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._press_global = None
        self._press_window = None
        super().mouseReleaseEvent(event)


# -------------------------------------------------------------------- canvas


class RuneCanvas(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(460, 390)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self._builder: patterns.PatternBuilder | None = None
        self._static: list[list[int]] = []
        self._hover: QPoint | None = None
        self._drawing = False
        self._hex = 32.0
        self._origin = (200.0, 200.0)

    # ---- public ----
    def set_points(self, points: Iterable[Iterable[int]]) -> None:
        self._static = patterns.normalize_points(points)
        self._builder = None
        self._drawing = False
        self.update()
        self.changed.emit()

    def points(self) -> list[list[int]]:
        if self._builder is not None:
            return self._builder.normalized()
        return [list(p) for p in self._static]

    def has_pattern(self) -> bool:
        return len(self.points()) >= 2

    def clear(self) -> None:
        self._builder = None
        self._static = []
        self._drawing = False
        self.update()
        self.changed.emit()

    def undo(self) -> None:
        if self._builder is not None and self._builder.undo():
            self.update()
            self.changed.emit()

    # ---- geometry ----
    def _base_transform(self) -> tuple[float, tuple[float, float]]:
        if self._builder is not None:
            return self._builder.hex_size, self._builder.origin
        hex_size = max(16.0, min(42.0, min(self.width(), self.height()) / 12.5))
        origin = (self.width() / 2.0, self.height() / 2.0)
        if len(self._static) >= 2:
            raw = [patterns.coord_to_px(q, r, hex_size) for q, r in self._static]
            min_x = min(p[0] for p in raw)
            max_x = max(p[0] for p in raw)
            min_y = min(p[1] for p in raw)
            max_y = max(p[1] for p in raw)
            origin = (self.width() / 2.0 - (min_x + max_x) / 2.0,
                      self.height() / 2.0 - (min_y + max_y) / 2.0)
        return hex_size, origin

    def _used(self, transform: tuple[float, tuple[float, float]]) -> set[tuple[int, int]]:
        if self._builder is not None:
            return set(self._builder.coords)
        return {(int(q), int(r)) for q, r in self._static}

    # ---- events ----
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.RightButton:
            self.undo()
            event.accept()
            return
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        hex_size, origin = self._base_transform()
        start = patterns.px_to_coord(pos.x(), pos.y(), hex_size, *origin)
        self._static = []
        self._builder = patterns.PatternBuilder(start, hex_size, origin)
        self._drawing = True
        self._hover = pos.toPoint()
        self.setFocus(Qt.MouseFocusReason)
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        self._hover = pos.toPoint()
        if self._drawing and self._builder is not None:
            if self._builder.feed(pos.x(), pos.y()):
                self.changed.emit()
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self._drawing:
            self._drawing = False
            if self._builder is not None and self._builder.empty:
                self._builder = None
            self.update()
            self.changed.emit()
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if not self._drawing:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Backspace, Qt.Key_Delete):
            self.undo()
            event.accept()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._builder = None
        self.update()
        super().resizeEvent(event)

    # ---- painting ----
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 13, 13)
        p.setClipPath(clip)
        p.fillRect(rect, QColor("#090612"))
        grad = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.75)
        grad.setColorAt(0.0, QColor(90, 52, 148, 38))
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(rect, grad)

        hex_size, origin = self._base_transform()
        self._hex, self._origin = hex_size, origin
        used = self._used((hex_size, origin))
        cursor = None
        if self._hover is not None:
            cursor = self._hover
        render.paint_grid(p, rect, hex_size, origin, cursor=cursor, used=used,
                          full_grid=True, faint=0.8)

        clock = 0.0
        if self._builder is not None:
            pts = self._builder.screen_points()
            if self._hover is not None:
                local = (float(self._hover.x()), float(self._hover.y()))
                from math import hypot
                if hypot(local[0] - pts[-1][0], local[1] - pts[-1][1]) > 1.0:
                    pts = [*pts, local]
            render.paint_rune(p, pts, hex_size, theme.WIP_TAIL, theme.WIP_HEAD,
                              time=clock, wobble=0.8,
                              node_count=len(self._builder.coords))
        elif len(self._static) >= 2:
            pts = render.convert_points(self._static, hex_size, origin)
            render.paint_rune(p, pts, hex_size, theme.EVAL_TAIL, theme.EVAL_HEAD,
                              time=0.0, wobble=0.45, node_count=len(pts))
        else:
            p.setPen(QColor(theme.MUTED))
            font = QFont(self.font())
            font.setPointSizeF(12.0)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.drawText(rect.adjusted(0, 0, 0, -18), Qt.AlignCenter, "Нарисуйте руну")
            small = QFont(self.font())
            small.setPointSizeF(8.8)
            p.setFont(small)
            p.setPen(QColor(theme.DIM))
            p.drawText(rect.adjusted(0, 42, 0, 0), Qt.AlignCenter,
                       "ЛКМ — рисовать по точкам  ·  ПКМ / Backspace — отменить отрезок")

        count = max(0, len(self.points()) - 1)
        if count:
            small = QFont(self.font())
            small.setPointSizeF(8.5)
            p.setFont(small)
            p.setPen(QColor(theme.DIM))
            p.drawText(rect.adjusted(0, 0, -14, -10), Qt.AlignRight | Qt.AlignBottom,
                       f"{count} сегм.")

        p.setClipping(False)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(clip)
        p.end()


# ---------------------------------------------------------------------- card


class RuneCard(QFrame):
    edit_requested = Signal(str)
    delete_requested = Signal(str)
    launch_requested = Signal(str)

    def __init__(self, rune: Rune, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.rune = rune
        self.setObjectName("Card")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(106)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 12, 12, 12)
        row.setSpacing(13)

        preview = QLabel()
        preview.setFixedSize(82, 82)
        preview.setPixmap(make_preview_pixmap(rune.points, 82))
        preview.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row.addWidget(preview)

        info = QVBoxLayout()
        info.setSpacing(3)
        name = QLabel(rune.name)
        name.setObjectName("CardName")
        name.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        info.addWidget(name)

        target_text = rune.target or "программа не выбрана"
        target = QLabel(elide(target_text, self.font(), 300))
        target.setObjectName("CardTarget")
        target.setToolTip(target_text)
        target.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        info.addWidget(target)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        seg = QLabel(f"{rune.segments} сегм.")
        seg.setObjectName("Chip")
        seg.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        chips.addWidget(seg)
        full_sig = rune.signature()
        signature = QLabel(full_sig if len(full_sig) <= 26 else full_sig[:25] + "…")
        signature.setObjectName("Dim")
        signature.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        signature.setToolTip(full_sig)
        chips.addWidget(signature)
        chips.addStretch(1)
        info.addLayout(chips)
        info.addStretch(1)
        row.addLayout(info, 1)

        actions = QHBoxLayout()
        actions.setSpacing(3)
        launch = QPushButton("▶")
        launch.setObjectName("Ghost")
        launch.setFixedSize(32, 32)
        launch.setStyleSheet("font-size: 15px;")
        launch.setToolTip("Проверить запуск")
        launch.setAccessibleName("Запустить руну")
        launch.clicked.connect(lambda: self.launch_requested.emit(self.rune.id))
        actions.addWidget(launch)
        edit = QPushButton("✎")
        edit.setObjectName("Ghost")
        edit.setFixedSize(32, 32)
        edit.setStyleSheet("font-size: 15px;")
        edit.setToolTip("Изменить руну")
        edit.setAccessibleName("Изменить руну")
        edit.clicked.connect(lambda: self.edit_requested.emit(self.rune.id))
        actions.addWidget(edit)
        delete = QPushButton("✕")
        delete.setObjectName("Danger")
        delete.setFixedSize(32, 32)
        delete.setStyleSheet("font-size: 15px;")
        delete.setToolTip("Удалить руну")
        delete.setAccessibleName("Удалить руну")
        delete.clicked.connect(lambda: self.delete_requested.emit(self.rune.id))
        actions.addWidget(delete)
        row.addLayout(actions)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.edit_requested.emit(self.rune.id)
            event.accept()
            return
        super().mouseReleaseEvent(event)


# -------------------------------------------------------------------- editor


class RuneEditorDialog(QDialog):
    def __init__(self, store: ConfigStore, rune: Rune | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.original = rune
        self.rune: Rune | None = None
        self._centered = False

        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setWindowTitle("RuneCast — руна")
        self.resize(960, 720)
        self.setMinimumSize(820, 620)
        self._hypr_timer = QTimer(self)
        self._hypr_timer.setSingleShot(True)
        self._hypr_timer.setInterval(120)
        self._hypr_timer.timeout.connect(self._hypr_try)
        self._hypr_attempts = 0
        self._rofi: QProcess | None = None
        self.finished.connect(self._stop_rofi)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 20, 26, 22)
        root.setSpacing(14)

        header = DragHeader(self)
        h = QHBoxLayout(header)
        h.setContentsMargins(0, 0, 0, 0)
        logo = QLabel()
        logo.setPixmap(render.make_logo(36))
        logo.setFixedSize(36, 36)
        h.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        title = QLabel("Изменить руну" if rune else "Новая руна")
        title.setObjectName("Title")
        subtitle = QLabel("Нарисуйте рисунок и привяжите к нему программу")
        subtitle.setObjectName("Subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        h.addSpacing(9)
        h.addLayout(titles)
        h.addStretch(1)
        close = QPushButton("✕")
        close.setObjectName("WindowButton")
        close.clicked.connect(self.reject)
        h.addWidget(close)
        root.addWidget(header)

        sep = QFrame()
        sep.setObjectName("Separator")
        sep.setFixedHeight(1)
        root.addWidget(sep)

        body = QHBoxLayout()
        body.setSpacing(18)
        root.addLayout(body, 1)

        self.canvas = RuneCanvas(self)
        body.addWidget(self.canvas, 1)

        form = QVBoxLayout()
        form.setSpacing(8)
        body.addLayout(form)

        def field_label(text: str) -> QLabel:
            lab = QLabel(text)
            lab.setObjectName("SectionTitle")
            return lab

        form.addWidget(field_label("НАЗВАНИЕ"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Например: Браузер")
        self.name_edit.setMaxLength(64)
        form.addWidget(self.name_edit)

        form.addSpacing(6)

        form.addWidget(field_label("ПРОГРАММА ИЛИ КОМАНДА"))
        self.target_edit = QLineEdit()
        self.target_edit.setPlaceholderText("kitty  ·  firefox  ·  bash -c '...'")
        form.addWidget(self.target_edit)
        path_row = QHBoxLayout()
        path_row.setSpacing(7)
        path_row.addStretch(1)
        rofi = QPushButton("Из rofi")
        rofi.setToolTip("Выбрать приложение в rofi или ввести команду вручную")
        rofi.clicked.connect(self._choose_rofi)
        path_row.addWidget(rofi)
        browse = QPushButton("Файл…")
        browse.setToolTip("Выбрать исполняемый файл или документ")
        browse.clicked.connect(self._browse)
        path_row.addWidget(browse)
        form.addLayout(path_row)
        form.addSpacing(6)

        form.addWidget(field_label("АРГУМЕНТЫ (НЕОБЯЗАТЕЛЬНО)"))
        self.args_edit = QLineEdit()
        self.args_edit.setPlaceholderText("--profile work")
        form.addWidget(self.args_edit)
        cmd_hint = QLabel(
            "<span style='color:#8f83b5; font-size:11px'>"
            "Команду можно вписать целиком: kitty --title RuneCast, firefox, "
            "bash -c '…'. Аргументы — только для простого запуска.</span>"
        )
        cmd_hint.setWordWrap(True)
        form.addWidget(cmd_hint)
        form.addSpacing(10)

        hint = QLabel(
            "Форма и ориентация должны совпадать; стартовая точка — любая. "
            "Проведите назад по линии, чтобы отменить отрезок."
        )
        hint.setWordWrap(True)
        hint.setObjectName("Muted")
        form.addWidget(hint)

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        self.error.setMinimumHeight(30)
        form.addWidget(self.error)
        form.addStretch(1)

        clear_row = QHBoxLayout()
        clear_row.addStretch(1)
        clear = QPushButton("Очистить рисунок")
        clear.setObjectName("Ghost")
        clear.setToolTip("Стереть нарисованную руну")
        clear.clicked.connect(self.canvas.clear)
        clear_row.addWidget(clear)
        form.addLayout(clear_row)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton("Сохранить")
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        form.addLayout(buttons)

        self.name_edit.setMinimumWidth(250)
        self.resize(960, 720)

        shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        shortcut.activated.connect(self._save)

        if rune is not None:
            self.name_edit.setText(rune.name)
            self.target_edit.setText(rune.target)
            self.target_edit.setCursorPosition(0)
            self.target_edit.setToolTip(rune.target)
            self.args_edit.setText(rune.args)
            self.canvas.set_points(rune.points)
            self.name_edit.setFocus()
        else:
            self.name_edit.setFocus()

    def paintEvent(self, event) -> None:  # noqa: N802
        paint_dark_window(self)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._centered:
            self._centered = True
            parent = self.parentWidget()
            if parent is not None:
                center = parent.mapToGlobal(parent.rect().center())
                self.move(center - self.rect().center())
        self._hypr_attempts = 0
        self._hypr_timer.start()

    def _hypr_try(self) -> None:
        if _hypr_try_float(self, "руна", 960, 720, allow_modal=True):
            return
        if self._hypr_attempts < 6:
            self._hypr_attempts += 1
            self._hypr_timer.start(100)

    def _choose_rofi(self) -> None:
        rofi = shutil.which("rofi")
        if rofi is None:
            self._show_error("rofi не найден в PATH.")
            return
        self._stop_rofi()
        entries = _desktop_commands()
        lines = [f"{name}  —  {command}" for name, command in entries]
        self._rofi = QProcess(self)
        self._rofi.setProgram(rofi)
        self._rofi.setArguments(["-dmenu", "-i", "-p", "Программа или команда"])
        self._rofi.finished.connect(self._rofi_finished)
        self._rofi.errorOccurred.connect(self._rofi_error)
        self._rofi_data = ("\n".join(lines) + "\n").encode("utf-8")
        # rofi must be above the always-on-top dialog and needs focus, so hide
        # our windows for a moment.
        self._rofi_parent = self.parentWidget()
        self.hide()
        if self._rofi_parent is not None:
            self._rofi_parent.hide()
        QTimer.singleShot(90, self._start_rofi)

    def _start_rofi(self) -> None:
        if self._rofi is None:
            return
        self._rofi.start()
        if not self._rofi.waitForStarted(1500):
            self._rofi_error(QProcess.FailedToStart)
            return
        self._rofi.write(getattr(self, "_rofi_data", b""))
        self._rofi.closeWriteChannel()

    def _restore_after_rofi(self) -> None:
        self.show()
        if self._rofi_parent is not None:
            self._rofi_parent.show()
            self._rofi_parent.raise_()
        self.raise_()
        self.activateWindow()

    def _stop_rofi(self, *_args) -> None:
        if self._rofi is not None:
            try:
                if self._rofi.state() != QProcess.NotRunning:
                    self._rofi.kill()
            except RuntimeError:
                pass
            self._rofi = None

    def _rofi_error(self, _error) -> None:
        self._restore_after_rofi()
        self._stop_rofi()
        self._show_error("Не удалось открыть rofi.")

    def _rofi_finished(self, _code: int, _status) -> None:
        if self._rofi is None:
            return
        output = bytes(self._rofi.readAllStandardOutput()).decode("utf-8", "replace").strip()
        self._restore_after_rofi()
        self._rofi.deleteLater()
        self._rofi = None
        if not output:
            return
        command = output.split("  —  ", 1)[-1].strip()
        if command:
            self.target_edit.setText(command)
            self.target_edit.setToolTip(command)
            self.args_edit.clear()

    def _browse(self) -> None:
        initial = self.target_edit.text().strip().strip('"')
        directory = str(Path.home())
        if initial and os.path.exists(initial):
            directory = str(Path(initial).parent)
        elif os.path.isdir("/usr/bin"):
            directory = "/usr/bin"
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите программу",
            directory,
            "Программы (*.desktop *.sh *.AppImage);;Все файлы (*)",
        )
        if path:
            self.target_edit.setText(os.path.normpath(path))

    def _show_error(self, text: str) -> None:
        self.error.setText(text)

    def _save(self) -> None:
        self.error.setText("")
        name = self.name_edit.text().strip()
        target = self.target_edit.text().strip().strip('"')
        if not name:
            self._show_error("Укажите название руны.")
            self.name_edit.setFocus()
            return
        points = self.canvas.points()
        if len(points) < 2:
            self._show_error("Нарисуйте руну: нужен хотя бы один отрезок.")
            self.canvas.setFocus()
            return
        if not target:
            self._show_error("Укажите программу, файл или ссылку.")
            self.target_edit.setFocus()
            return
        exclude = self.original.id if self.original else None
        duplicate = self.store.config.is_duplicate(points, exclude_id=exclude)
        if duplicate is not None:
            self._show_error(f"Такая руна уже существует: «{duplicate.name}».")
            return
        self.rune = Rune(
            name=name,
            points=patterns.normalize_points(points),
            target=target,
            args=self.args_edit.text().strip(),
            workdir=self.original.workdir if self.original else "",
            id=self.original.id if self.original else uuid.uuid4().hex,
        )
        self.accept()


# ------------------------------------------------------------------ settings


class SettingsWindow(QWidget):
    config_changed = Signal()
    quit_requested = Signal()
    notify = Signal(str, str, str)

    def __init__(self, store: ConfigStore) -> None:
        super().__init__(None)
        self.store = store
        self._centered = False
        self._density_timer = QTimer(self)
        self._density_timer.setSingleShot(True)
        self._density_timer.setInterval(260)
        self._density_timer.timeout.connect(self._commit_density)
        self._veil_timer = QTimer(self)
        self._veil_timer.setSingleShot(True)
        self._veil_timer.setInterval(260)
        self._veil_timer.timeout.connect(self._commit_veil)
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(lambda: self._status.setText(""))
        self._hypr_timer = QTimer(self)
        self._hypr_timer.setSingleShot(True)
        self._hypr_timer.setInterval(100)
        self._hypr_timer.timeout.connect(self._hypr_try)
        self._hypr_attempts = 0

        # A dialog is floated by Hyprland; a plain Window would be tiled.
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint
                            | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("RuneCast — настройки")
        self.resize(1140, 760)
        self.setMinimumSize(980, 660)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 20)
        root.setSpacing(14)

        header = DragHeader(self)
        h = QHBoxLayout(header)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(11)

        logo = QLabel()
        logo.setPixmap(render.make_logo(46))
        logo.setFixedSize(46, 46)
        h.addWidget(logo)

        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel("RUNE CAST")
        title.setObjectName("Title")
        subtitle = QLabel("рисование рун · Hex Casting style")
        subtitle.setObjectName("Subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        h.addLayout(titles)
        h.addStretch(1)

        self.hotkey_chip = QLabel("WIN + D")
        self.hotkey_chip.setObjectName("ChipAccent")
        self.hotkey_chip.setToolTip("Win+D — сетка рун; Win+Shift+D — это окно")
        h.addWidget(self.hotkey_chip)

        hide_hint = "Скрыть (открыть снова по Win + Shift + D)"
        minimize = QPushButton("—")
        minimize.setObjectName("WindowButton")
        minimize.setToolTip(hide_hint)
        minimize.clicked.connect(self.hide_to_tray)
        h.addWidget(minimize)
        close = QPushButton("✕")
        close.setObjectName("WindowButton")
        close.setToolTip(hide_hint)
        close.setStyleSheet(
            "QPushButton#WindowButton:hover { background: rgba(222,98,98,0.28); color: #ffd5d5; }"
        )
        close.clicked.connect(self.hide_to_tray)
        h.addWidget(close)
        root.addWidget(header)

        sep = QFrame()
        sep.setObjectName("Separator")
        sep.setFixedHeight(1)
        root.addWidget(sep)

        body = QHBoxLayout()
        body.setSpacing(18)
        root.addLayout(body, 1)

        left = QVBoxLayout()
        left.setSpacing(11)
        body.addLayout(left, 1)
        list_header = QHBoxLayout()
        list_title = QLabel("РУНЫ")
        list_title.setObjectName("SectionTitle")
        list_header.addWidget(list_title)
        self.count_chip = QLabel("0")
        self.count_chip.setObjectName("Chip")
        list_header.addWidget(self.count_chip)
        list_header.addStretch(1)
        add = QPushButton("＋  Новая руна")
        add.setObjectName("Primary")
        add.clicked.connect(self.add_rune)
        list_header.addWidget(add)
        left.addLayout(list_header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        self.list_widget = QWidget()
        self.list_widget.setObjectName("ListHost")
        self.cards = QVBoxLayout(self.list_widget)
        self.cards.setContentsMargins(0, 0, 6, 6)
        self.cards.setSpacing(9)
        self.scroll.setWidget(self.list_widget)
        left.addWidget(self.scroll, 1)

        status_row = QHBoxLayout()
        self._status = QLabel("")
        self._status.setObjectName("Dim")
        status_row.addWidget(self._status)
        status_row.addStretch(1)
        config_hint = QLabel("Конфиг: config.json в папке RuneCast")
        config_hint.setObjectName("Dim")
        status_row.addWidget(config_hint)
        left.addLayout(status_row)

        sidebar = QVBoxLayout()
        sidebar.setSpacing(11)
        body.addLayout(sidebar)

        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QFrame.NoFrame)
        side_scroll.setFixedWidth(332)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_scroll.viewport().setAutoFillBackground(False)
        side_host = QWidget()
        side = QVBoxLayout(side_host)
        side.setContentsMargins(0, 0, 6, 0)
        side.setSpacing(11)
        side_scroll.setWidget(side_host)
        sidebar.addWidget(side_scroll, 1)

        behaviour = QFrame()
        behaviour.setObjectName("SideCard")
        b = QVBoxLayout(behaviour)
        b.setContentsMargins(14, 13, 14, 13)
        b.setSpacing(9)
        btitle = QLabel("ПОВЕДЕНИЕ")
        btitle.setObjectName("SectionTitle")
        b.addWidget(btitle)

        self.full_grid = QCheckBox("Показывать всю сетку точек")
        self.full_grid.setToolTip("Сетка всегда рисуется поверх любых окон")
        self.full_grid.toggled.connect(lambda v: self._mutate("full_grid", v))
        b.addWidget(self.full_grid)

        b.addSpacing(2)
        keys_label = QLabel("ГОРЯЧИЕ КЛАВИШИ")
        keys_label.setObjectName("SectionTitle")
        b.addWidget(keys_label)
        keys = QLabel("Win + D — открыть сетку, Esc — закрыть\n"
                      "Win + Shift + D — настройки")
        keys.setObjectName("Muted")
        b.addWidget(keys)

        b.addSpacing(2)
        density_label = QLabel("ПЛОТНОСТЬ СЕТКИ")
        density_label.setObjectName("SectionTitle")
        b.addWidget(density_label)
        self.density_value = QLabel("100%")
        self.density_value.setObjectName("Dim")
        self.density_slider = QSlider(Qt.Horizontal)
        self.density_slider.setRange(60, 160)
        self.density_slider.setSingleStep(5)
        self.density_slider.setValue(100)
        self.density_slider.valueChanged.connect(self._on_density_preview)
        self.density_slider.sliderReleased.connect(self._commit_density)
        b.addWidget(self.density_slider)
        b.addWidget(self.density_value)

        b.addSpacing(2)
        veil_label = QLabel("ЗАТЕМНЕНИЕ ФОНА")
        veil_label.setObjectName("SectionTitle")
        b.addWidget(veil_label)
        self.veil_value = QLabel("0% · окна видны")
        self.veil_value.setObjectName("Dim")
        self.veil_slider = QSlider(Qt.Horizontal)
        self.veil_slider.setRange(0, 80)
        self.veil_slider.setSingleStep(5)
        self.veil_slider.setValue(0)
        self.veil_slider.valueChanged.connect(self._on_veil_preview)
        self.veil_slider.sliderReleased.connect(self._commit_veil)
        b.addWidget(self.veil_slider)
        b.addWidget(self.veil_value)

        b.addSpacing(2)
        special_label = QLabel("СПЕЦ. WORKSPACE")
        special_label.setObjectName("SectionTitle")
        b.addWidget(special_label)
        self.special_edit = QLineEdit()
        self.special_edit.setPlaceholderText("пусто — текущий; например runecast")
        self.special_edit.setToolTip(
            "Пусто — сетка на текущем столе, окна под ней чёткие. Если указать "
            "имя, Win+D разместит сетку на special:<имя>; там фон размывает "
            "blur.special из Hyprland."
        )
        self.special_edit.editingFinished.connect(self._commit_special)
        b.addWidget(self.special_edit)
        special_hint = QLabel(
            "<span style='color:#8f83b5; font-size:11px'>"
            "Сетка будет на отдельном спец-столе и выше обычных окон.</span>"
        )
        special_hint.setWordWrap(True)
        b.addWidget(special_hint)
        side.addWidget(behaviour)

        help_card = QFrame()
        help_card.setObjectName("SideCard")
        hc = QVBoxLayout(help_card)
        hc.setContentsMargins(14, 13, 14, 13)
        hc.setSpacing(8)
        ht = QLabel("КАК ЭТО РАБОТАЕТ")
        ht.setObjectName("SectionTitle")
        hc.addWidget(ht)
        help = QLabel(
            "<b>1.</b> Нажмите Win + D — сетка появится поверх любых окон.<br>"
            "<b>2.</b> Зажмите ЛКМ и ведите по точкам.<br>"
            "<b>3.</b> Отпустите ЛКМ — руна применится, сетка останется открытой. "
            "Рисуйте дальше; Esc — закрыть, ПКМ — отменить рисунок."
        )
        help.setWordWrap(True)
        help.setStyleSheet("font-size: 12px;")
        hc.addWidget(help)
        note = QLabel(
            "<span style='color:#9689b9; font-size:11px'>Форма и ориентация должны совпадать, "
            "стартовая точка — любая. Проведите назад по линии, чтобы отменить отрезок.</span>"
        )
        note.setWordWrap(True)
        hc.addWidget(note)
        side.addWidget(help_card)
        side.addStretch(1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        open_folder = QPushButton("Папка конфига")
        open_folder.setObjectName("Ghost")
        open_folder.clicked.connect(self._open_config_folder)
        footer.addWidget(open_folder)
        footer.addStretch(1)
        tray = QPushButton("Скрыть")
        tray.setToolTip(hide_hint)
        tray.clicked.connect(self.hide_to_tray)
        footer.addWidget(tray)
        quit_btn = QPushButton("Выход")
        quit_btn.setObjectName("Danger")
        quit_btn.clicked.connect(self.quit_requested.emit)
        footer.addWidget(quit_btn)
        sidebar.addLayout(footer)

        self.reload()

    # ------------------------------------------------------------- lifecycle

    def paintEvent(self, event) -> None:  # noqa: N802
        paint_dark_window(self)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._centered:
            self._centered = True
            self.center_on_cursor_screen()
        self._hypr_attempts = 0
        self._hypr_timer.start()

    def _hypr_try(self) -> None:
        if _hypr_try_float(self, "настройки", 1140, 760):
            return
        if self._hypr_attempts < 6:
            self._hypr_attempts += 1
            self._hypr_timer.start(100)

    def center_on_cursor_screen(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        width = min(1140, max(980, geo.width() - 80))
        height = min(760, max(660, geo.height() - 70))
        self.resize(width, height)
        self.move(geo.center() - QPoint(width // 2, height // 2))

    def show_and_raise(self) -> None:
        self.reload()
        if self.isMinimized():
            self.showNormal()
        if not self.isVisible():
            self.center_on_cursor_screen()
        self.show()
        self.raise_()
        self.activateWindow()

    def hide_to_tray(self) -> None:
        self.hide()

    def closeEvent(self, event) -> None:  # noqa: N802
        event.ignore()
        self.hide()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------- config ui

    def reload(self) -> None:
        cfg = self.store.config

        for widget in (self.full_grid, self.density_slider, self.veil_slider,
                       self.special_edit):
            widget.blockSignals(True)
        try:
            self.full_grid.setChecked(cfg.full_grid)
            self.density_slider.setValue(round(cfg.grid_density * 100))
            self.veil_slider.setValue(round(cfg.veil * 100))
            self.special_edit.setText(cfg.special_workspace)
        finally:
            for widget in (self.full_grid, self.density_slider, self.veil_slider,
                           self.special_edit):
                widget.blockSignals(False)

        self._update_hotkey_chip()
        self._update_density_label()
        self._update_veil_label()
        self._rebuild_cards()

    def _update_hotkey_chip(self) -> None:
        self.hotkey_chip.setText("WIN + D")

    def _rebuild_cards(self) -> None:
        while self.cards.count():
            item = self.cards.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        runes = self.store.config.runes
        self.count_chip.setText(str(len(runes)))
        if not runes:
            empty = QFrame()
            empty.setObjectName("FieldCard")
            empty.setStyleSheet(
                "QFrame#FieldCard { background:#0f0b1a; border:1px dashed #34264f; border-radius:13px; }"
            )
            v = QVBoxLayout(empty)
            v.setContentsMargins(20, 28, 20, 28)
            v.setSpacing(6)
            empty_title = QLabel("Пока ни одной руны")
            empty_title.setObjectName("CardName")
            empty_title.setAlignment(Qt.AlignCenter)
            v.addWidget(empty_title)
            empty_text = QLabel("Нажмите «Новая руна», нарисуйте рисунок\nи выберите программу.")
            empty_text.setObjectName("Muted")
            empty_text.setAlignment(Qt.AlignCenter)
            v.addWidget(empty_text)
            v.addSpacing(6)
            create = QPushButton("Создать первую руну")
            create.setObjectName("Primary")
            create.clicked.connect(self.add_rune)
            wrapper = QHBoxLayout()
            wrapper.addStretch(1)
            wrapper.addWidget(create)
            wrapper.addStretch(1)
            v.addLayout(wrapper)
            self.cards.addWidget(empty)
        else:
            for rune in runes:
                card = RuneCard(rune)
                card.edit_requested.connect(self.edit_rune)
                card.delete_requested.connect(self.delete_rune)
                card.launch_requested.connect(self.launch_rune)
                self.cards.addWidget(card)
        self.cards.addStretch(1)

    def _mutate(self, attr: str, value) -> None:
        setattr(self.store.config, attr, value)
        self.store.save()
        self.config_changed.emit()

    # ------------------------------------------------------------- actions

    def add_rune(self) -> None:
        dialog = RuneEditorDialog(self.store, None, self)
        if dialog.exec() == QDialog.Accepted and dialog.rune is not None:
            self.store.add_rune(dialog.rune)
            self.reload()
            self.config_changed.emit()
            self.notify.emit("Руна создана", f"{dialog.rune.name} готова к использованию", "ok")
            self._flash("Руна добавлена")

    def edit_rune(self, rune_id: str) -> None:
        rune = self.store.config.find(rune_id)
        if rune is None:
            return
        dialog = RuneEditorDialog(self.store, rune, self)
        if dialog.exec() == QDialog.Accepted and dialog.rune is not None:
            self.store.update_rune(dialog.rune)
            self.reload()
            self.config_changed.emit()
            self._flash("Изменения сохранены")

    def delete_rune(self, rune_id: str) -> None:
        rune = self.store.config.find(rune_id)
        if rune is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Удалить руну")
        box.setText(f"Удалить руну «{rune.name}»?")
        box.setIcon(QMessageBox.Question)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.setDefaultButton(QMessageBox.No)
        if box.exec() != QMessageBox.Yes:
            return
        self.store.remove_rune(rune_id)
        self.reload()
        self.config_changed.emit()
        self._flash("Руна удалена")

    def launch_rune(self, rune_id: str) -> None:
        rune = self.store.config.find(rune_id)
        if rune is None:
            return
        try:
            launcher.launch_rune(rune)
        except Exception as exc:  # noqa: BLE001
            box = QMessageBox(self)
            box.setWindowTitle("Не удалось запустить")
            box.setText(str(exc))
            box.setIcon(QMessageBox.Warning)
            box.exec()

    # ------------------------------------------------------------- settings

    def _on_density_preview(self, value: int) -> None:
        self.density_value.setText(f"{value}%")
        self.store.config.grid_density = value / 100.0
        self._density_timer.start()

    def _update_density_label(self) -> None:
        value = round(self.store.config.grid_density * 100)
        self.density_value.setText(f"{value}%")

    def _commit_density(self) -> None:
        self._density_timer.stop()
        self.store.config.grid_density = self.density_slider.value() / 100.0
        self.store.save()
        self.config_changed.emit()

    def _on_veil_preview(self, value: int) -> None:
        self._update_veil_label(value)
        self.store.config.veil = value / 100.0
        self._veil_timer.start()

    def _update_veil_label(self, value: int | None = None) -> None:
        if value is None:
            value = round(self.store.config.veil * 100)
        if value <= 0:
            self.veil_value.setText("0% · окна видны")
        else:
            self.veil_value.setText(f"{value}%")

    def _commit_veil(self) -> None:
        self._veil_timer.stop()
        self.store.config.veil = self.veil_slider.value() / 100.0
        self.store.save()
        self.config_changed.emit()

    def _commit_special(self) -> None:
        name = hyprland.safe_special(self.special_edit.text())
        self.special_edit.setText(name)
        self.store.config.special_workspace = name
        self.store.save()
        self.config_changed.emit()

    def _open_config_folder(self) -> None:
        folder = self.store.path.parent
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _flash(self, text: str) -> None:
        self._status.setText(text)
        self._flash_timer.start(3200)
