#!/usr/bin/env python3
"""Generate the extension's PNG icons from RuneCast's icon."""

from pathlib import Path

try:
    from PIL import Image
except Exception:  # Pillow is optional: the icons are committed as well.
    Image = None

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "extension" / "icons"
SIZES = (16, 32, 48, 96, 128, 256)

# The desktop app's assets live one level above, at the repository root.
# Inside the omegonel rice the layout is the same: runecast/firefox + runecast/assets.
SOURCE_CANDIDATES = (
    ROOT.parent / "assets" / "icon.png",
    Path.home() / "runecast" / "assets" / "icon.png",
)


def main() -> None:
    source = next((path for path in SOURCE_CANDIDATES if path.exists()), None)
    if source is None or Image is None:
        if (OUT / "icon-128.png").exists():
            print("source icon or Pillow unavailable; keeping the committed icons")
            return
        raise SystemExit("source icon or Pillow unavailable and no icons are committed")

    OUT.mkdir(parents=True, exist_ok=True)
    image = Image.open(source).convert("RGBA")
    for size in SIZES:
        resized = image.resize((size, size), Image.LANCZOS)
        target = OUT / f"icon-{size}.png"
        resized.save(target, optimize=True)
        print(target)


if __name__ == "__main__":
    main()
