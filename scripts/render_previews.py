"""
render_previews.py — rasterise mock-up SVGs to PNG for inspection.

Written as a script because a shell glob for this is a trap: `1*.svg` matches both `1-a.svg`
and `10-a.svg`, and scraping width/height out of two files at once produces a window size that
is neither of them. Here each SVG is read on its own, its own root width and height are used,
and the file is named exactly.

    .venv/bin/python scripts/render_previews.py docs/mockups/frequency
    .venv/bin/python scripts/render_previews.py docs/mockups/frequency --only 1 2
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def chromium() -> str:
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        found = shutil.which(name)
        if found:
            return found
    sys.exit("no chromium or chrome binary on PATH")


def render(folder: Path, only: tuple[str, ...], scale: float) -> int:
    browser = chromium()
    targets = sorted(folder.glob("*.svg"))
    if only:
        targets = [f for f in targets if f.stem.split("-")[0] in only]
    made = 0
    for svg in targets:
        head = svg.read_text(encoding="utf-8")[:400]
        width = re.search(r'\bwidth="(\d+)"', head)
        height = re.search(r'\bheight="(\d+)"', head)
        if not (width and height):
            print(f"  {svg.name}: no root width/height, skipped")
            continue
        out = folder / f"preview-{svg.stem}.png"
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
               f"--force-device-scale-factor={scale}",
               f"--window-size={width.group(1)},{height.group(1)}",
               f"--screenshot={out}", svg.resolve().as_uri()]
        subprocess.run(cmd, check=False, capture_output=True, timeout=120)
        if out.exists():
            made += 1
            print(f"  {out.name}  {width.group(1)}x{height.group(1)}")
        else:
            print(f"  {svg.name}: chromium wrote nothing")
    return made


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", default="docs/mockups/frequency")
    parser.add_argument("--only", nargs="*", default=(), help="mock-up letters, e.g. --only 1 4")
    parser.add_argument("--scale", type=float, default=1.5)
    args = parser.parse_args()
    folder = (ROOT / args.folder) if not Path(args.folder).is_absolute() else Path(args.folder)
    if not folder.is_dir():
        sys.exit(f"{folder} is not a directory")
    made = render(folder, tuple(args.only), args.scale)
    print(f"{made} preview(s) in {folder}")


if __name__ == "__main__":
    main()
