"""Generate README screenshots and the application icon (dev tool).

Run from the project root:
    QT_QPA_PLATFORM=offscreen .venv/bin/python tools/preview.py

Everything is painted with the same render module the application uses.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication  # noqa: E402

from runecast import patterns, render, theme  # noqa: E402
from runecast.config import ConfigStore, Rune  # noqa: E402
from runecast.settings_ui import RuneEditorDialog, SettingsWindow  # noqa: E402

DOCS = ROOT / "docs"
ASSETS = ROOT / "assets"


def sample_store() -> ConfigStore:
    store = ConfigStore(Path(tempfile.mkdtemp()) / "config.json")
    store.load()
    samples = [
        ("Браузер", ("E", "NE", "SE", "SW", "W", "NW", "NE"),
         "/usr/bin/firefox"),
        ("Терминал", ("SE", "SW", "W", "NW", "NE", "E"),
         "/usr/bin/kitty"),
        ("Проводник", ("NE", "E", "SE", "SW", "W"), "/usr/bin/nautilus"),
        ("Калькулятор", ("E", "SE", "NE", "E", "SE"),
         "/usr/bin/gnome-calculator"),
    ]
    for name, dirs, target in samples:
        points = patterns.points_from_dirs([patterns.DIR_NAMES.index(d) for d in dirs])
        store.config.runes.append(Rune(name, points, target))
    return store


def make_wallpaper(width: int, height: int) -> QImage:
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor("#070a12"))
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing, True)
    base = QLinearGradient(0, 0, width, height)
    base.setColorAt(0.0, QColor("#0b1524"))
    base.setColorAt(0.45, QColor("#121025"))
    base.setColorAt(1.0, QColor("#1c0d26"))
    p.fillRect(0, 0, width, height, base)

    blobs = [
        (width * 0.12, height * 0.16, width * 0.38, QColor(40, 100, 190, 80)),
        (width * 0.82, height * 0.18, width * 0.42, QColor(120, 52, 190, 70)),
        (width * 0.62, height * 0.92, width * 0.5, QColor(28, 150, 160, 48)),
        (width * 0.25, height * 0.92, width * 0.35, QColor(190, 58, 140, 42)),
    ]
    for cx, cy, radius, color in blobs:
        grad = QRadialGradient(cx, cy, radius)
        grad.setColorAt(0.0, color)
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(0, 0, width, height, grad)

    # Faint abstract "desktop" shapes, like blurred windows behind the veil.
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 8))
    p.drawRoundedRect(int(width * 0.52), int(height * 0.16), int(width * 0.38),
                      int(height * 0.45), 24, 24)
    p.setBrush(QColor(255, 255, 255, 6))
    p.drawRoundedRect(int(width * 0.57), int(height * 0.24), int(width * 0.28),
                      int(height * 0.3), 18, 18)

    # Desktop icons.
    for i in range(4):
        p.setBrush(QColor(220, 230, 255, 20))
        p.drawRoundedRect(42, 190 + i * 108, 66, 66, 14, 14)
        p.setBrush(QColor(220, 230, 255, 11))
        p.drawRoundedRect(50, 264 + i * 108, 50, 5, 2, 2)
    p.end()
    return image


def draw_cursor(p: QPainter, x: float, y: float) -> None:
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    path = QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x + 10, y + 23)
    path.lineTo(x + 14.5, y + 15.5)
    path.lineTo(x + 23, y + 15)
    path.closeSubpath()
    p.setPen(QPen(QColor(10, 8, 14, 220), 2.4))
    p.setBrush(QColor(248, 246, 255))
    p.drawPath(path)
    p.restore()


def overlay_preview() -> QImage:
    width, height = 1600, 1000
    image = make_wallpaper(width, height)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing, True)
    rect = QRectF(0, 0, width, height)
    hex_size = render.hex_size_for(width, height, 1.0)
    origin = (width / 2.0, height / 2.0)

    dirs = [patterns.DIR_NAMES.index(d) for d in ("E", "NE", "SE", "SW", "W", "NW", "NE")]
    pts = patterns.points_from_dirs(dirs)
    screen_pts = render.convert_points(pts, hex_size, origin)
    cursor = QPointF(screen_pts[-1][0] + hex_size * 0.7, screen_pts[-1][1] - hex_size * 0.15)

    render.paint_veil(p, rect, cursor, opacity=0.08)
    render.paint_grid(p, rect, hex_size, origin, cursor=cursor,
                      used={tuple(x) for x in pts}, full_grid=True, faint=1.0)
    render.paint_rune(
        p,
        [*screen_pts, (cursor.x(), cursor.y())],
        hex_size,
        theme.WIP_TAIL,
        theme.WIP_HEAD,
        time=0.55,
        wobble=1.0,
        node_count=len(pts),
    )
    draw_cursor(p, cursor.x() + 2, cursor.y() + 2)
    p.end()
    return image


def compose_window(pixmap: QPixmap, margin: int = 30,
                   bg: tuple[int, int] = (1200, 820)) -> QImage:
    width, height = bg
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor("#06040b"))
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing, True)
    grad = QRadialGradient(width * 0.5, height * 0.3, max(width, height) * 0.75)
    grad.setColorAt(0.0, QColor(72, 40, 120, 60))
    grad.setColorAt(0.65, QColor(10, 7, 17, 0))
    grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(0, 0, width, height, grad)

    x = (width - pixmap.width()) // 2
    y = (height - pixmap.height()) // 2
    for offset, alpha in ((10, 55), (6, 80), (2, 110)):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, alpha))
        p.drawRoundedRect(x + offset, y + offset + 2, pixmap.width(), pixmap.height(), 20, 20)
    p.drawPixmap(x, y, pixmap)
    p.end()
    return image


def main() -> int:
    DOCS.mkdir(exist_ok=True)
    ASSETS.mkdir(exist_ok=True)
    app = QApplication([])
    app.setStyle("Fusion")
    check = ASSETS / "check.svg"
    app.setStyleSheet(theme.qss(str(check).replace("\\", "/")))

    store = sample_store()

    def grab_widget(widget, width: int, height: int) -> QPixmap:
        # WA_DontShowOnScreen lays the widget out without handing it to the
        # offscreen compositor (which would clip anything outside 800x800).
        widget.setAttribute(Qt.WA_DontShowOnScreen, True)
        widget.resize(width, height)
        widget.show()
        app.processEvents()
        widget.resize(width, height)
        app.processEvents()
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.transparent)
        widget.render(pixmap)
        widget.hide()
        return pixmap

    settings = SettingsWindow(store)
    settings_pix = grab_widget(settings, 1140, 760)
    compose_window(settings_pix, bg=(1200, 820)).save(str(DOCS / "settings.png"))

    rune = store.config.runes[0]
    editor = RuneEditorDialog(store, rune, None)
    editor.setAttribute(Qt.WA_DontShowOnScreen, True)
    editor.resize(960, 720)
    editor.show()
    app.processEvents()
    editor.resize(960, 720)
    editor.canvas.setFocus()
    app.processEvents()
    editor_pix = QPixmap(960, 720)
    editor_pix.fill(Qt.transparent)
    editor.render(editor_pix)
    editor.hide()
    compose_window(editor_pix, bg=(1020, 780)).save(str(DOCS / "editor.png"))

    overlay_preview().save(str(DOCS / "overlay.png"))

    icon = render.make_logo(256)
    icon.save(str(ASSETS / "icon.png"))
    print("wrote docs/overlay.png, docs/settings.png, docs/editor.png, assets/icon.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
