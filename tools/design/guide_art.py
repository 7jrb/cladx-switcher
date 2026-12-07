"""Turn the GPT-made guide pictures into light, see-through assets for the welcome guide.

    python tools/design/guide_art.py            # tools/design/out/guide_*.png -> assets/guide/*.png

The pictures are lit objects on a near-black ground. Each one is cropped to its subject, fitted
to 3:2 at 720x480 (shown at 360x240 on a 2x screen) and the dark ground becomes transparent:
alpha follows brightness and the colour is un-blended from black, so the glow sits on any glass
surface of the app the same way it sat on black. A soft edge fade hides any leftover noise.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "tools" / "design" / "out"
DST = ROOT / "assets" / "guide"
NAMES = {"guide_accounts": "accounts", "guide_relay": "relay", "guide_auto": "auto"}
W, H = 720, 480
FLOOR, KNEE = 14.0, 70.0          # brightness that stays fully clear / reaches full opacity


def subject_box(rgb: np.ndarray) -> tuple[int, int, int, int]:
    lit = rgb.max(axis=2) > 46
    ys, xs = np.nonzero(lit)
    if not len(xs):
        return 0, 0, rgb.shape[1], rgb.shape[0]
    x0, x1 = np.percentile(xs, [0.2, 99.8])
    y0, y1 = np.percentile(ys, [0.2, 99.8])
    pad_x, pad_y = (x1 - x0) * 0.04 + 14, (y1 - y0) * 0.06 + 14
    x0, x1 = max(0, x0 - pad_x), min(rgb.shape[1], x1 + pad_x)
    y0, y1 = max(0, y0 - pad_y), min(rgb.shape[0], y1 + pad_y)
    # grow the shorter side so the box is 3:2 around the subject's centre
    cx, cy, bw, bh = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
    if bw / bh < W / H:
        bw = bh * W / H
    else:
        bh = bw * H / W
    return int(cx - bw / 2), int(cy - bh / 2), int(cx + bw / 2), int(cy + bh / 2)


def edge_fade(w: int, h: int, margin: float = 0.05) -> np.ndarray:
    def ramp(n: int) -> np.ndarray:
        t = np.linspace(0.0, 1.0, n)
        r = np.clip(np.minimum(t, 1 - t) / margin, 0, 1)
        return r * r * (3 - 2 * r)
    return np.outer(ramp(h), ramp(w))


def convert(src: Path, dst: Path) -> None:
    img = Image.open(src).convert("RGB")
    box = subject_box(np.asarray(img))
    canvas = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), (0, 0, 0))
    canvas.paste(img, (-box[0], -box[1]))               # a box past the edge stays black
    rgb = np.asarray(canvas.resize((W, H), Image.Resampling.LANCZOS)).astype(np.float32)
    peak = rgb.max(axis=2)
    alpha = np.clip((peak - FLOOR) / KNEE, 0.0, 1.0)
    alpha = alpha * alpha * (3 - 2 * alpha) * edge_fade(W, H)
    colour = np.where(alpha[..., None] > 0.004, rgb / np.maximum(alpha[..., None], 0.004), 0)
    out = np.dstack([np.clip(colour, 0, 255), alpha * 255]).astype(np.uint8)
    dst.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").save(dst, optimize=True)
    print(f"{src.name} -> {dst.relative_to(ROOT)}  {dst.stat().st_size // 1024} KB")


def main() -> int:
    done = 0
    for stem, name in NAMES.items():
        src = SRC / f"{stem}.png"
        if src.is_file():
            convert(src, DST / f"{name}.png")
            done += 1
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
