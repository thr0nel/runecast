"""All painting: hex grid, glowing rune strokes, logo and previews."""

from __future__ import annotations

from math import cos, hypot, pi, sin, sqrt
from typing import Iterable, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)

from . import patterns, theme

SCREEN_POINTS = Sequence[tuple[float, float]]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        round(lerp(a.red(), b.red(), t)),
        round(lerp(a.green(), b.green(), t)),
        round(lerp(a.blue(), b.blue(), t)),
        round(lerp(a.alpha(), b.alpha(), t)),
    )


def screen_color(c: QColor) -> QColor:
    """Hex Casting's screenCol(): brighten a colour by 50% for the inner stroke."""
    return QColor((c.red() + 255) // 2, (c.green() + 255) // 2, (c.blue() + 255) // 2, c.alpha())


def with_alpha(c: QColor, alpha: int) -> QColor:
    out = QColor(c)
    out.setAlpha(max(0, min(255, int(alpha))))
    return out


def hex_size_for(width: float, height: float, density: float = 1.0) -> float:
    # Hex Casting: sqrt(width * height / 512); density lets the desktop grid be tuned.
    base = sqrt(max(width, 1.0) * max(height, 1.0) / 512.0)
    return max(18.0, base / max(0.4, min(2.0, density)))


def palette_for(kind: str) -> tuple[QColor, QColor]:
    if kind == "ok":
        return theme.EVAL_TAIL, theme.EVAL_HEAD
    if kind == "error":
        return theme.ERROR_TAIL, theme.ERROR_HEAD
    if kind == "unresolved":
        return theme.UNRESOLVED_TAIL, theme.UNRESOLVED_HEAD
    return theme.WIP_TAIL, theme.WIP_HEAD


# ---------------------------------------------------------------- background


def paint_veil(painter: QPainter, rect: QRectF, cursor: QPointF | None = None,
               opacity: float = 1.0) -> None:
    """Optional dark veil. opacity=0 means fully transparent (windows visible)."""
    opacity = clamp(opacity, 0.0, 1.0)
    if opacity <= 0.005:
        return
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.fillRect(rect, QColor(7, 5, 12, int(196 * opacity)))

    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor(56, 30, 96, int(58 * opacity)))
    grad.setColorAt(0.45, QColor(12, 8, 20, 0))
    grad.setColorAt(1.0, QColor(82, 34, 104, int(44 * opacity)))
    painter.fillRect(rect, grad)

    center = cursor if cursor is not None else rect.center()
    radius = max(rect.width(), rect.height()) * 0.55
    halo = QRadialGradient(center, radius)
    halo.setColorAt(0.0, QColor(120, 70, 190, int(26 * opacity)))
    halo.setColorAt(0.55, QColor(80, 40, 140, int(10 * opacity)))
    halo.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(rect, halo)

    vignette = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.78)
    vignette.setColorAt(0.35, QColor(0, 0, 0, 0))
    vignette.setColorAt(1.0, QColor(0, 0, 0, int(105 * opacity)))
    painter.fillRect(rect, vignette)
    painter.restore()


# --------------------------------------------------------------------- grid


def _hexagon(x: float, y: float, radius: float) -> QPolygonF:
    return QPolygonF([
        QPointF(x + radius * cos(2 * pi * i / 6.0), y + radius * sin(2 * pi * i / 6.0))
        for i in range(6)
    ])


def _grid_bounds(rect: QRectF, hex: float, origin: tuple[float, float]) -> tuple[int, int, int, int]:
    ox, oy = origin
    corners = (
        (rect.left(), rect.top()),
        (rect.right(), rect.top()),
        (rect.left(), rect.bottom()),
        (rect.right(), rect.bottom()),
    )
    coords = [patterns.px_to_coord(x, y, hex, ox, oy) for x, y in corners]
    qs = [c[0] for c in coords]
    rs = [c[1] for c in coords]
    return min(qs) - 2, max(qs) + 2, min(rs) - 2, max(rs) + 2


def paint_grid(
    painter: QPainter,
    rect: QRectF,
    hex: float,
    origin: tuple[float, float],
    cursor: QPointF | None = None,
    used: set[tuple[int, int]] | None = None,
    full_grid: bool = True,
    faint: float = 1.0,
) -> None:
    """Hex dot lattice + the bright guide dots Hex Casting shows around the cursor."""
    used = used or set()
    ox, oy = origin
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(Qt.NoPen)

    base_radius = max(1.3, hex * 0.050)
    base_alpha = int(62 * clamp(faint, 0.0, 1.5))
    if full_grid and base_alpha > 0:
        qmin, qmax, rmin, rmax = _grid_bounds(rect, hex, origin)
        for q in range(qmin, qmax + 1):
            for r in range(rmin, rmax + 1):
                x, y = patterns.coord_to_px(q, r, hex, ox, oy)
                if (x < rect.left() - hex or x > rect.right() + hex or
                        y < rect.top() - hex or y > rect.bottom() + hex):
                    continue
                shadow_alpha = 9 if (q, r) in used else int(46 * faint)
                painter.setBrush(QColor(0, 0, 0, shadow_alpha))
                painter.drawPolygon(_hexagon(x, y, base_radius * 1.8))
                if (q, r) in used:
                    painter.setBrush(QColor(210, 200, 220, 13))
                else:
                    painter.setBrush(QColor(210, 200, 220, base_alpha))
                painter.drawPolygon(_hexagon(x, y, base_radius))

    if cursor is not None:
        cx, cy = cursor.x(), cursor.y()
        center = patterns.px_to_coord(cx, cy, hex, ox, oy)
        guide_radius = 3
        for dq in range(-guide_radius, guide_radius + 1):
            for dr in range(-guide_radius, guide_radius + 1):
                if patterns.hex_distance((dq, dr), (0, 0)) > guide_radius:
                    continue
                coord = (center[0] + dq, center[1] + dr)
                if coord in used:
                    continue
                x, y = patterns.coord_to_px(coord[0], coord[1], hex, ox, oy)
                dist = hypot(x - cx, y - cy)
                t = clamp(1.0 - (dist - hex) / (guide_radius * hex), 0.0, 1.0)
                if t <= 0.0:
                    continue
                radius = max(1.0, t * hex * 0.080)
                color = QColor(
                    int(255 * lerp(0.4, 0.5, t)),
                    int(255 * lerp(0.8, 1.0, t)),
                    int(255 * lerp(0.7, 0.9, t)),
                    int(255 * t),
                )
                painter.setBrush(QColor(0, 0, 0, int(90 * t)))
                painter.drawPolygon(_hexagon(x, y, radius * 2.4))
                if t > 0.3:
                    painter.setBrush(QColor(color.red(), color.green(), color.blue(),
                                            int(46 * t)))
                    painter.drawPolygon(_hexagon(x, y, radius * 2.5))
                painter.setBrush(color)
                painter.drawPolygon(_hexagon(x, y, radius))
    painter.restore()


# ------------------------------------------------------------------- strokes


def _gradient(points: SCREEN_POINTS, tail: QColor, head: QColor,
              start_alpha: int = 255) -> QLinearGradient:
    start = QPointF(*points[0])
    end = QPointF(*points[-1])
    if hypot(end.x() - start.x(), end.y() - start.y()) < 2.0:
        # Closed/looping rune: stretch the gradient over its farthest point.
        farthest = max(points, key=lambda p: hypot(p[0] - start.x(), p[1] - start.y()))
        end = QPointF(*farthest)
        if hypot(end.x() - start.x(), end.y() - start.y()) < 2.0:
            end = QPointF(start.x() + 1.0, start.y() + 1.0)
    grad = QLinearGradient(start, end)
    grad.setColorAt(0.0, with_alpha(tail, start_alpha))
    grad.setColorAt(1.0, with_alpha(head, start_alpha))
    return grad


def zappy_path(points: SCREEN_POINTS, hex: float, time: float = 0.0,
               wobble: float = 1.0, hops: int = 9) -> QPainterPath:
    """Hand-drawn lightning wobble, loosely matching Hex Casting's makeZappy."""
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0][0], points[0][1])
    if len(points) < 2:
        return path

    cumulative = 0.0
    for i in range(len(points) - 1):
        x1, y1 = points[i]
        x2, y2 = points[i + 1]
        seg = hypot(x2 - x1, y2 - y1)
        if seg <= 0.001:
            continue
        if wobble <= 0.001:
            path.lineTo(x2, y2)
            cumulative += seg
            continue
        for j in range(1, hops + 1):
            t = j / hops
            env = clamp(8.0 * (0.5 - abs(0.5 - t)), 0.0, 1.0)
            amp = min(hex * 0.11, seg * 0.10) * env * wobble
            phase = (cumulative + seg * t) / max(hex, 1.0) * 2.0
            ox = sin(phase * 1.17 + time * 2.1 + i * 0.83) * amp
            oy = cos(phase * 0.93 + time * 2.55 + i * 1.27) * amp
            path.lineTo(x1 + (x2 - x1) * t + ox, y1 + (y2 - y1) * t + oy)
        cumulative += seg
    return path


def paint_rune(
    painter: QPainter,
    screen_points: SCREEN_POINTS,
    hex: float,
    tail: QColor,
    head: QColor,
    *,
    time: float = 0.0,
    alpha: float = 1.0,
    wobble: float = 1.0,
    show_start: bool = True,
    node_count: int | None = None,
    glow: bool = True,
) -> None:
    if not screen_points or alpha <= 0.001:
        return
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setOpacity(clamp(alpha, 0.0, 1.0))
    painter.setBrush(Qt.NoBrush)

    if len(screen_points) >= 2:
        path = zappy_path(screen_points, hex, time, wobble)
        core = screen_color(tail), screen_color(head)

        if glow:
            dark = QPen(QColor(0, 0, 0, 115), max(2.0, hex * 0.20))
            dark.setCapStyle(Qt.RoundCap)
            dark.setJoinStyle(Qt.RoundJoin)
            painter.setPen(dark)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path)

        layers: list[tuple[float, int, QColor, QColor]] = []
        if glow:
            layers.append((0.36, 20, tail, head))
            layers.append((0.175, 62, tail, head))
        layers.append((0.100, 145, tail, head))
        layers.append((0.056, 255, core[0], core[1]))
        for width_mul, alpha_value, c1, c2 in layers:
            grad = _gradient(screen_points, c1, c2, alpha_value)
            pen = QPen(QBrush(grad), max(1.2, hex * width_mul))
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(path)

        count = len(screen_points) if node_count is None else min(node_count, len(screen_points))
        node_radius = max(1.2, hex * 0.048)
        for i in range(1, count):
            x, y = screen_points[i]
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 95))
            painter.drawPolygon(_hexagon(x, y, node_radius * 2.7))
            painter.setBrush(with_alpha(head, 32))
            painter.drawPolygon(_hexagon(x, y, node_radius * 2.1))
            painter.setBrush(with_alpha(head, 235))
            painter.drawPolygon(_hexagon(x, y, node_radius))

    if show_start:
        x, y = screen_points[0]
        start_radius = max(2.0, hex * 0.105)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 115))
        painter.drawPolygon(_hexagon(x, y, start_radius * 2.8))
        painter.setBrush(QColor(91, 123, 215, 54))
        painter.drawPolygon(_hexagon(x, y, start_radius * 2.4))
        painter.setBrush(QColor(91, 123, 215, 180))
        painter.drawPolygon(_hexagon(x, y, start_radius * 1.35))
        painter.setBrush(theme.START_DOT)
        painter.drawPolygon(_hexagon(x, y, start_radius))
        painter.setBrush(QColor(255, 255, 255, 105))
        painter.drawPolygon(_hexagon(x, y, start_radius * 0.42))
    painter.restore()


def convert_points(points: Iterable[Sequence[int]], hex: float,
                   origin: tuple[float, float]) -> list[tuple[float, float]]:
    return [patterns.coord_to_px(p[0], p[1], hex, origin[0], origin[1]) for p in points]


def paint_rune_normalized(
    painter: QPainter,
    points: Iterable[Sequence[int]],
    hex: float,
    origin: tuple[float, float],
    tail: QColor = theme.EVAL_TAIL,
    head: QColor = theme.EVAL_HEAD,
    **kwargs: object,
) -> None:
    pts = convert_points(patterns.normalize_points(points), hex, origin)
    paint_rune(painter, pts, hex, tail, head, **kwargs)  # type: ignore[arg-type]


# ------------------------------------------------------------------ previews


def paint_pattern_preview(
    painter: QPainter,
    points: Iterable[Sequence[int]],
    rect: QRectF,
    *,
    faint_grid: bool = True,
    wobble: float = 0.55,
) -> None:
    pts = patterns.normalize_points(points)
    if len(pts) < 2:
        return
    hex_size, origin_x, origin_y = patterns.fit_transform(
        pts, rect.width(), rect.height(), padding=rect.width() * 0.11, base=0.88
    )
    origin = (origin_x + rect.left(), origin_y + rect.top())
    screen_pts = convert_points(pts, hex_size, origin)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    if faint_grid:
        paint_grid(painter, rect, hex_size, origin, None, None, True, faint=0.55)
    paint_rune(painter, screen_pts, hex_size, theme.EVAL_TAIL, theme.EVAL_HEAD,
               time=0.0, wobble=wobble)
    painter.restore()


# --------------------------------------------------------------------- logo


def make_logo(size: int = 64) -> QPixmap:
    """A small glowing hex-rune logo drawn in code (no external assets)."""
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    s = float(size)
    cx = cy = s / 2.0

    p.setPen(Qt.NoPen)
    p.setBrush(QColor(13, 9, 23, 245))
    p.drawPolygon(_hexagon(cx, cy, s * 0.46))

    for width, alpha in ((s * 0.17, 22), (s * 0.075, 70), (s * 0.032, 230)):
        pen = QPen(QColor(207, 160, 243, alpha), width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(_hexagon(cx, cy, s * 0.385))

    # Little rune: a zigzag with a blue start dot.
    hex = s * 0.105
    origin = (cx - hex * 0.85, cy + hex * 0.95)
    dirs = [patterns.DIR_NAMES.index(n) for n in ("NE", "SE", "SE", "NE")]
    pts = patterns.points_from_dirs(dirs)
    screen_pts = convert_points(pts, hex, origin)
    p.setBrush(Qt.NoBrush)
    for width, color, alpha in (
        (s * 0.09, QColor(120, 70, 190), 45),
        (s * 0.038, QColor(254, 203, 230), 235),
        (s * 0.018, QColor(255, 244, 252), 255),
    ):
        pen = QPen(with_alpha(color, alpha), width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        path = QPainterPath(QPointF(*screen_pts[0]))
        for point in screen_pts[1:]:
            path.lineTo(point[0], point[1])
        p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(theme.START_DOT)
    p.drawPolygon(_hexagon(screen_pts[0][0], screen_pts[0][1], s * 0.042))
    p.end()
    return pm


def make_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(make_logo(size))
    return icon
