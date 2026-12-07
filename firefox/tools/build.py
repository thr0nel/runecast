#!/usr/bin/env python3
"""Pack the extension into an XPI (a zip with manifest.json at its root)."""

from __future__ import annotations

import json
import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "extension"
DIST = ROOT / "dist"


def main() -> pathlib.Path:
    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    DIST.mkdir(parents=True, exist_ok=True)
    target = DIST / f"runecast_firefox-{version}.xpi"

    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SOURCE.rglob("*")):
            if not path.is_file():
                continue
            if path.name.startswith("."):
                continue
            archive.write(path, path.relative_to(SOURCE).as_posix())

    print(target)
    return target


if __name__ == "__main__":
    main()
