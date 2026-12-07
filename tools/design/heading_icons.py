"""Cut the GPT-made icon sheets into the see-through icons the app shows next to titles and menu items.

    python tools/design/heading_icons.py            # tools/design/out/*_sheet.png -> assets/icons/*.png

Two sheets, each lit glass symbols in rows on pure black: icons_sheet.png (gpt_jobs/heading_icons.json,
20 window and section headings) and menu_icons_sheet.png (gpt_jobs/menu_icons.json, 16 menu items). Each cell is cropped to its symbol, fitted into a 128 px square (shown at 16-40 px on
a 2x screen) and the black ground becomes transparent the way guide_art.py does it: alpha follows
brightness and the colour is un-blended from black, so the glow sits on the app's dark glass the
same way it sat on black.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tools" / "design" / "out"
DST = ROOT / "assets" / "icons"
NAMES = [                         # the sheet's order, left to right, top to bottom
    "relay", "warmup", "usage_history", "search",
    "sync", "modes", "settings", "add_account",
    "tokens", "relay_history", "security", "autopilot",
    "shortcuts", "library", "projects", "usage",
    "general", "backup", "floating", "compact",
]
MENU_NAMES = [
    "tag", "note", "calendar", "palette",
    "picture", "undo", "link", "rename",
    "folder", "power", "trash", "pin",
    "guide", "language", "open_window", "bell",
]
SHEETS = [("icons_sheet.png", NAMES), ("menu_icons_sheet.png", MENU_NAMES)]
SIZE = 128
FLOOR, KNEE = 10.0, 60.0          # brightness that stays fully clear / reaches full opacity
LIT = 34                          # what counts as part of a symbol when finding its box


def runs(mask: np.ndarray, gap: int = 18) -> list[tuple[int, int]]:
    """Stretches where `mask` is on, joining ones split by less than `gap` (a glow's dim seam)."""
    idx = np.nonzero(mask)[0]
    if not len(idx):
        return []
    out, start, last = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - last > gap:
            out.append((start, last))
            start = i
        last = i
    out.append((start, last))
    return out


def boxes(rgb: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Each symbol's box, row by row: the sheet's rows and columns are not evenly spaced, so they
    are found from where the light is rather than from a fixed grid."""
    lit = rgb.max(axis=2) > LIT
    found = []
    for y0, y1 in runs(lit.any(axis=1)):
        for x0, x1 in runs(lit[y0:y1 + 1].any(axis=0)):
            ys = np.nonzero(lit[y0:y1 + 1, x0:x1 + 1].any(axis=1))[0]
            found.append((x0, y0 + ys.min(), x1, y0 + ys.max()))
    return found


def cut(rgb: np.ndarray, box: tuple[int, int, int, int]) -> Image.Image:
    bx0, by0, bx1, by1 = box
    cell = np.zeros_like(rgb)
    cell[by0:by1 + 1, bx0:bx1 + 1] = rgb[by0:by1 + 1, bx0:bx1 + 1]   # a neighbour's glow never leaks in
    side = max(bx1 - bx0, by1 - by0) * 1.08 + 6
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    crop = (int(cx - side / 2), int(cy - side / 2), int(cx + side / 2), int(cy + side / 2))
    canvas = Image.new("RGB", (crop[2] - crop[0], crop[3] - crop[1]), (0, 0, 0))
    canvas.paste(Image.fromarray(cell), (-crop[0], -crop[1]))
    out = np.asarray(canvas.resize((SIZE, SIZE), Image.Resampling.LANCZOS)).astype(np.float32)
    alpha = np.clip((out.max(axis=2) - FLOOR) / KNEE, 0.0, 1.0)
    alpha = alpha * alpha * (3 - 2 * alpha)
    colour = np.where(alpha[..., None] > 0.004, out / np.maximum(alpha[..., None], 0.004), 0)
    return Image.fromarray(np.dstack([np.clip(colour, 0, 255), alpha * 255]).astype(np.uint8), "RGBA")


def main() -> int:
    DST.mkdir(parents=True, exist_ok=True)
    for sheet, names in SHEETS:
        src = OUT / sheet
        if not src.is_file():
            print(f"missing {src}")
            return 1
        rgb = np.asarray(Image.open(src).convert("RGB"))
        found = boxes(rgb)
        if len(found) != len(names):
            print(f"{sheet}: found {len(found)} symbols, expected {len(names)}: {found}")
            return 1
        for name, box in zip(names, found):
            path = DST / f"{name}.png"
            cut(rgb, box).save(path, optimize=True)
            print(f"{name:<14} {path.stat().st_size // 1024} KB")
    about = Image.open(ROOT / "assets" / "studio_emblem.png").convert("RGBA")   # About: the app's own mark
    about.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
    about.save(DST / "about.png", optimize=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
