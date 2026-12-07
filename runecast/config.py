"""Persisted configuration for RuneCast (Linux)."""

from __future__ import annotations

import json
import logging
import os
import shlex
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import patterns

log = logging.getLogger(__name__)

APP_DIR_NAME = "RuneCast"
CONFIG_VERSION = 1


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / APP_DIR_NAME
    return Path.home() / ".config" / APP_DIR_NAME


def split_args(raw: str) -> list[str]:
    raw = (raw or "").strip()
    if not raw:
        return []
    try:
        parts = shlex.split(raw)
    except ValueError:
        parts = raw.split()
    return parts


@dataclass
class Rune:
    name: str
    points: list[list[int]]
    target: str
    args: str = ""
    workdir: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def normalized(self) -> list[list[int]]:
        return patterns.normalize_points(self.points)

    @property
    def segments(self) -> int:
        return max(0, len(self.points) - 1)

    def signature(self) -> str:
        pts = self.normalized()
        names: list[str] = []
        for i in range(len(pts) - 1):
            dq = pts[i + 1][0] - pts[i][0]
            dr = pts[i + 1][1] - pts[i][1]
            for name, (ddq, ddr) in zip(patterns.DIR_NAMES, patterns.DIR_DELTAS):
                if (dq, dr) == (ddq, ddr):
                    names.append(name)
                    break
        return " ".join(names)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["points"] = self.normalized()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Rune":
        points = data.get("points")
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError("rune points must be a list with at least two dots")
        clean: list[list[int]] = []
        for p in points:
            if not (isinstance(p, (list, tuple)) and len(p) == 2):
                raise ValueError("bad rune point")
            clean.append([int(p[0]), int(p[1])])
        name = str(data.get("name") or "Без названия").strip() or "Без названия"
        target = str(data.get("target") or "").strip()
        return cls(
            name=name[:64],
            points=patterns.normalize_points(clean),
            target=target,
            args=str(data.get("args") or ""),
            workdir=str(data.get("workdir") or ""),
            id=str(data.get("id") or uuid.uuid4().hex),
        )


@dataclass
class AppConfig:
    runes: list[Rune] = field(default_factory=list)
    full_grid: bool = True
    grid_density: float = 1.0
    veil: float = 0.0
    special_workspace: str = ""
    version: int = CONFIG_VERSION

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        cfg = cls()
        cfg.full_grid = bool(data.get("full_grid", cfg.full_grid))
        try:
            cfg.grid_density = min(1.6, max(0.6, float(data.get("grid_density", 1.0))))
        except (TypeError, ValueError):
            cfg.grid_density = 1.0
        try:
            cfg.veil = min(0.8, max(0.0, float(data.get("veil", 0.0))))
        except (TypeError, ValueError):
            cfg.veil = 0.0
        cfg.special_workspace = str(data.get("special_workspace") or "").strip()[:40]
        runes = data.get("runes")
        if isinstance(runes, list):
            for item in runes:
                if not isinstance(item, dict):
                    continue
                try:
                    rune = Rune.from_dict(item)
                except (TypeError, ValueError) as exc:
                    log.warning("Skipping invalid rune: %s", exc)
                    continue
                if any(patterns.points_equal(rune.points, other.points) for other in cfg.runes):
                    log.warning("Skipping duplicate rune %r", rune.name)
                    continue
                cfg.runes.append(rune)
        return cfg

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": CONFIG_VERSION,
            "runes": [r.to_dict() for r in self.runes],
            "full_grid": self.full_grid,
            "grid_density": self.grid_density,
            "veil": self.veil,
            "special_workspace": self.special_workspace,
        }

    def find(self, rune_id: str) -> Rune | None:
        for rune in self.runes:
            if rune.id == rune_id:
                return rune
        return None

    def match(self, points: Iterable[Iterable[int]]) -> Rune | None:
        return patterns.match_rune(points, self.runes)  # type: ignore[return-value]

    def is_duplicate(self, points: Iterable[Iterable[int]],
                     exclude_id: str | None = None) -> Rune | None:
        key = patterns.pattern_key(points)
        for rune in self.runes:
            if rune.id == exclude_id:
                continue
            if patterns.pattern_key(rune.points) == key:
                return rune
        return None


class ConfigStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_dir() / "config.json")
        self.config = AppConfig()
        self.first_run = not self.path.exists()

    def load(self) -> AppConfig:
        if not self.path.exists():
            self.config = AppConfig()
            self.first_run = True
            return self.config
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("root must be an object")
            self.config = AppConfig.from_dict(raw)
            self.first_run = False
        except Exception as exc:  # noqa: BLE001
            log.exception("Could not read config %s: %s", self.path, exc)
            self._backup_broken_config()
            self.config = AppConfig()
            self.first_run = True
        return self.config

    def _backup_broken_config(self) -> None:
        try:
            broken = self.path.with_suffix(".broken.json")
            self.path.replace(broken)
            log.warning("Broken config moved to %s", broken)
        except OSError:
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.config.to_dict(), ensure_ascii=False, indent=2),
                           encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            log.exception("Could not save config to %s", self.path)

    def add_rune(self, rune: Rune) -> None:
        self.config.runes.append(rune)
        self.save()

    def update_rune(self, rune: Rune) -> None:
        for i, current in enumerate(self.config.runes):
            if current.id == rune.id:
                self.config.runes[i] = rune
                break
        self.save()

    def remove_rune(self, rune_id: str) -> None:
        self.config.runes = [r for r in self.config.runes if r.id != rune_id]
        self.save()
