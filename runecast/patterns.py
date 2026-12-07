"""Rune geometry, matching and the dot-to-dot drawing state machine.

The grid, direction order and snapping rules are a faithful re-implementation of
Hex Casting's `HexCoord` / `HexDir` / `HexPattern` (MIT, (c) gamma-delta):

* axial coordinates (q, r), six neighbours;
* pixel position: x = sqrt(3) * (q + r/2) * size, y = 1.5 * r * size;
* a pattern is an ordered chain of lattice points, no 180 degree turns and no
  re-used edges.

Only the geometry is shared -- no assets or code are copied verbatim.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import atan2, hypot, pi, sqrt
from typing import Iterable, Sequence

SQRT3 = sqrt(3.0)
TAU = 2.0 * pi

# Same order as HexDir in Hex Casting: NE, E, SE, SW, W, NW.
DIR_NAMES: tuple[str, ...] = ("NE", "E", "SE", "SW", "W", "NW")
DIR_DELTAS: tuple[tuple[int, int], ...] = (
    (1, -1),  # NE
    (1, 0),   # E
    (0, 1),   # SE
    (-1, 1),  # SW
    (-1, 0),  # W
    (0, -1),  # NW
)

Coord = tuple[int, int]
Points = list[list[int]]


def opposite(direction: int) -> int:
    return (direction + 3) % 6


def coord_to_px(q: float, r: float, size: float, ox: float = 0.0, oy: float = 0.0) -> tuple[float, float]:
    """Axial hex coordinate -> pixel coordinate (Hex Casting's coordToPx)."""
    return (SQRT3 * size * (q + r / 2.0) + ox, 1.5 * size * r + oy)


def px_to_coord(x: float, y: float, size: float, ox: float = 0.0, oy: float = 0.0) -> Coord:
    """Pixel coordinate -> nearest axial hex coordinate (cube rounding)."""
    qf = (x - ox) / (SQRT3 * size) - (y - oy) / (3.0 * size)
    rf = (y - oy) / (1.5 * size)
    sf = -qf - rf

    q = round(qf)
    r = round(rf)
    s = round(sf)

    dq = abs(q - qf)
    dr = abs(r - rf)
    ds = abs(s - sf)

    if dq > dr and dq > ds:
        q = -r - s
    elif dr > ds:
        r = -q - s
    else:
        s = -q - r

    return int(q), int(r)


def snap_direction(dx: float, dy: float) -> int:
    """Snap a vector to one of the six hex directions (Hex Casting formula)."""
    angle = atan2(dy, dx)
    sector = round(angle / (pi / 3.0))
    return int((sector + 1) % 6)


def hex_distance(a: Coord, b: Coord) -> int:
    dq = a[0] - b[0]
    dr = a[1] - b[1]
    return (abs(dq) + abs(dq + dr) + abs(dr)) // 2


def normalize_points(points: Iterable[Sequence[int]]) -> Points:
    """Translate a chain so its first point is (0, 0)."""
    pts = [(int(p[0]), int(p[1])) for p in points]
    if not pts:
        return []
    oq, orr = pts[0]
    return [[q - oq, r - orr] for q, r in pts]


def points_from_dirs(dirs: Iterable[int], start: Coord = (0, 0)) -> Points:
    q, r = start
    pts: Points = [[q, r]]
    for d in dirs:
        dq, dr = DIR_DELTAS[d]
        q += dq
        r += dr
        pts.append([q, r])
    return pts


def pattern_key(points: Iterable[Sequence[int]]) -> tuple[tuple[int, int], ...]:
    """Orientation-preserving canonical key used for exact matching."""
    return tuple((p[0], p[1]) for p in normalize_points(points))


def points_equal(a: Iterable[Sequence[int]], b: Iterable[Sequence[int]]) -> bool:
    return pattern_key(a) == pattern_key(b)


def match_rune(points: Iterable[Sequence[int]], runes: Iterable[object]) -> object | None:
    """Return the first rune whose normalized point chain equals `points`."""
    key = pattern_key(points)
    if len(key) < 2:
        return None
    for rune in runes:
        if pattern_key(getattr(rune, "points")) == key:
            return rune
    return None


@dataclass
class PatternBuilder:
    """Interactive chain builder following Hex Casting's drawing rules.

    Feed it the mouse position in pixels; it advances one dot when the pointer
    has travelled far enough, snapping to the 6 hex directions. Dragging back
    along the last segment undoes it, exactly like retracing in the mod.
    """

    start: Coord
    hex_size: float
    origin: tuple[float, float]
    coords: list[Coord] = field(init=False)
    dirs: list[int] = field(default_factory=list)
    _edges: list[frozenset[Coord]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.coords = [self.start]

    @property
    def current(self) -> Coord:
        return self.coords[-1]

    @property
    def empty(self) -> bool:
        return not self.dirs

    def screen_points(self) -> list[tuple[float, float]]:
        ox, oy = self.origin
        return [coord_to_px(q, r, self.hex_size, ox, oy) for q, r in self.coords]

    def normalized(self) -> Points:
        return normalize_points(self.coords)

    def feed(self, mx: float, my: float) -> bool:
        """Advance/undo one dot. Returns True when the drawn chain changed."""
        ax, ay = coord_to_px(*self.current, self.hex_size, *self.origin)
        dx, dy = mx - ax, my - ay
        threshold = self.hex_size * 0.78
        if dx * dx + dy * dy < threshold * threshold:
            return False

        direction = snap_direction(dx, dy)
        if self.dirs and direction == opposite(self.dirs[-1]):
            # Retracing the previous segment undoes it.
            self.dirs.pop()
            self.coords.pop()
            self._edges.pop()
            return True

        dq, dr = DIR_DELTAS[direction]
        target = (self.current[0] + dq, self.current[1] + dr)
        edge = frozenset((self.current, target))
        if edge in self._edges:
            return False

        self.dirs.append(direction)
        self.coords.append(target)
        self._edges.append(edge)
        return True

    def undo(self) -> bool:
        if not self.dirs:
            return False
        self.dirs.pop()
        self.coords.pop()
        self._edges.pop()
        return True

    def clear(self) -> None:
        self.coords = [self.start]
        self.dirs.clear()
        self._edges.clear()


def fit_transform(points: Iterable[Sequence[int]], width: float, height: float,
                  padding: float = 10.0, base: float = 0.85) -> tuple[float, float, float]:
    """Return (hex_size, origin_x, origin_y) that centres a pattern in a box."""
    pts = normalize_points(points)
    if not pts:
        return 20.0, width / 2.0, height / 2.0

    raw = [coord_to_px(q, r, 1.0) for q, r in pts]
    min_x = min(p[0] for p in raw)
    max_x = max(p[0] for p in raw)
    min_y = min(p[1] for p in raw)
    max_y = max(p[1] for p in raw)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)

    usable_w = max(width - 2 * padding, 1.0)
    usable_h = max(height - 2 * padding, 1.0)
    scale = min(usable_w / span_x, usable_h / span_y) * base
    scale = max(scale, 2.0)

    origin_x = width / 2.0 - (min_x + max_x) / 2.0 * scale
    origin_y = height / 2.0 - (min_y + max_y) / 2.0 * scale
    return scale, origin_x, origin_y


def approximate_pixel_length(points: Iterable[Sequence[float]]) -> float:
    pts = list(points)
    return sum(hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
               for i in range(len(pts) - 1))
