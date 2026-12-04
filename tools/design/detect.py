"""Find every UI element on a clean Codex sheet (flat black background) and its exact rim bounds.

    python tools/design/detect.py assets/brand/sheets/frames_controls.png [OUT_preview.png]

Prints one line per element, row by row: index, x, y, w, h (rim to rim, glow excluded).
"""
from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

STEP = 4


def components(lum: Image.Image, thr: int = 26) -> list[tuple[int, int, int, int]]:
    small = lum.resize((lum.width // STEP, lum.height // STEP), Image.BOX)
    w, h = small.size
    px = small.load()
    seen = bytearray(w * h)
    boxes = []
    for y in range(h):
        for x in range(w):
            if seen[y * w + x] or px[x, y] <= thr:
                continue
            q = deque([(x, y)]); seen[y * w + x] = 1
            x0 = x1 = x; y0 = y1 = y; n = 0
            while q:
                cx, cy = q.popleft(); n += 1
                x0, x1, y0, y1 = min(x0, cx), max(x1, cx), min(y0, cy), max(y1, cy)
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx] and px[nx, ny] > thr:
                        seen[ny * w + nx] = 1; q.append((nx, ny))
            if n >= 12:
                boxes.append((x0 * STEP, y0 * STEP, (x1 + 1) * STEP, (y1 + 1) * STEP))
    return boxes


def rim_edge(vals: list[int]) -> int:
    """Index of the sharpest brightness rise (the rim), scanning from outside in."""
    best, at = -1, 0
    for i in range(1, len(vals)):
        d = vals[i] - vals[i - 1]
        if d > best:
            best, at = d, i
    return at


def refine(lum: Image.Image, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = box
    cy = (y0 + y1) // 2
    probe_x = x0 + (x1 - x0) // 3          # away from centred content
    span = 28
    L = rim_edge([lum.getpixel((x, cy)) for x in range(x0 - 4, x0 + span)]) + x0 - 4
    R = x1 + 4 - rim_edge([lum.getpixel((x, cy)) for x in range(x1 + 4, x1 - span, -1)])
    T = rim_edge([lum.getpixel((probe_x, y)) for y in range(y0 - 4, y0 + span)]) + y0 - 4
    B = y1 + 4 - rim_edge([lum.getpixel((probe_x, y)) for y in range(y1 + 4, y1 - span, -1)])
    return L, T, R - L + 1, B - T + 1


def detect(path: Path) -> list[tuple[int, int, int, int]]:
    lum = ImageOps.grayscale(Image.open(path).convert("RGB"))
    boxes = [refine(lum, b) for b in components(lum)]
    inside = lambda a, b: a is not b and a[0] >= b[0] - 2 and a[1] >= b[1] - 2 and a[0] + a[2] <= b[0] + b[2] + 2 and a[1] + a[3] <= b[1] + b[3] + 2
    boxes = [a for a in boxes if not any(inside(a, b) for b in boxes) and a[2] >= 30 and a[3] >= 30]
    boxes.sort(key=lambda b: (b[1] + b[3] // 2) // 60 * 100000 + b[0])   # rows, then left to right
    return boxes


if __name__ == "__main__":
    src = Path(sys.argv[1])
    found = detect(src)
    for i, (x, y, w, h) in enumerate(found):
        print(f"{i:2d}  {x:5d} {y:5d} {w:4d} {h:4d}")
    if len(sys.argv) > 2:
        im = Image.open(src).convert("RGB"); d = ImageDraw.Draw(im)
        for i, (x, y, w, h) in enumerate(found):
            d.rectangle((x, y, x + w - 1, y + h - 1), outline=(0, 255, 255)); d.text((x + 3, y + 3), str(i), fill=(0, 255, 255))
        im.save(sys.argv[2])
