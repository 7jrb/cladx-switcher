"""Cut the account badges and the Cladx emblem out of their Codex images.

    python tools/design/badges.py

Inputs (real Codex pixels on flat black):
  assets/brand/sheets/badges.png   8 numbered glass badges I..VIII, 4x2 grid
  assets/brand/cladx-emblem.png    the app emblem

Outputs:
  assets/badges/base.png           the empty glass badge (numeral painted out), shared by all
  assets/badges/glyph_<n>.png      numeral n as a white alpha mask, same canvas as base.png;
                                   the app tints it with the account colour at run time
  assets/studio_emblem.png         only with --emblem: the Cladx emblem with transparent
                                   surroundings (the previous one is kept as studio_emblem_v1.png)

Background removal follows slice.py: inside the rim the pixels stay opaque, outside the alpha
comes from the glow's brightness so the halo survives on any surface.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
SHEET = ROOT / "assets" / "brand" / "sheets" / "badges.png"
EMBLEM_SRC = ROOT / "assets" / "brand" / "cladx-emblem.png"
OUT = ROOT / "assets" / "badges"
EMBLEM_OUT = ROOT / "assets" / "studio_emblem.png"
CANVAS = 192          # every badge is centred on a CANVAS x CANVAS square
SS = 4                # mask supersampling


def _rounded_mask(size: tuple[int, int], box: tuple[int, int, int, int], radius: float) -> np.ndarray:
    w, h = size
    big = Image.new("L", (w * SS, h * SS), 0)
    x0, y0, x1, y1 = box
    ImageDraw.Draw(big).rounded_rectangle((x0 * SS, y0 * SS, (x1 + 1) * SS - 1, (y1 + 1) * SS - 1),
                                          radius=radius * SS, fill=255)
    return np.asarray(big.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0


def _cutout(rgb: np.ndarray, box: tuple[int, int, int, int], radius: float, gain: float) -> np.ndarray:
    """RGBA: opaque inside the rounded rim, glow-derived alpha outside (colour un-premultiplied)."""
    h, w, _ = rgb.shape
    inside = _rounded_mask((w, h), box, radius)
    lum = rgb.max(axis=2) / 255.0
    glow = np.clip((lum - 0.03) * gain, 0, 1)
    alpha = np.maximum(inside, glow)
    safe = np.where(alpha > 1e-3, alpha, 1.0)[..., None]
    # outside the rim the sheet is "glow over black": divide it back out so it is not darkened twice
    colour = np.where(inside[..., None] > 0.5, rgb, np.clip(rgb / safe, 0, 255))
    return np.dstack([colour, alpha * 255]).astype(np.uint8)


def _blur(a: np.ndarray, r: int = 6, passes: int = 3) -> np.ndarray:
    """Float gaussian-ish blur (repeated box blur); PIL cannot blur float images."""
    out = a.astype(np.float32)
    for _ in range(passes):
        for axis in (0, 1):
            pad = [(0, 0)] * out.ndim
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis)
            hi = np.take(c, range(2 * r + 1, c.shape[axis]), axis=axis)
            lo = np.take(c, range(0, c.shape[axis] - 2 * r - 1), axis=axis)
            out = (hi - lo) / (2 * r + 1)
    return out


def _bbox(lum: np.ndarray, thr: int = 60) -> tuple[int, int, int, int]:
    ys, xs = np.where(lum > thr)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def build_badges() -> None:
    sheet = np.asarray(Image.open(SHEET).convert("RGB")).astype(np.float32)
    H, W, _ = sheet.shape
    cw, ch = W // 4, H // 2
    OUT.mkdir(parents=True, exist_ok=True)
    base_written = False
    for n in range(1, 9):
        r, c = divmod(n - 1, 4)
        cell = sheet[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw]
        x0, y0, x1, y1 = _bbox(cell.max(axis=2))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        half = CANVAS / 2
        top, left = int(cy - half), int(cx - half)
        crop = cell[top:top + CANVAS, left:left + CANVAS]
        box = (x0 - left, y0 - top, x1 - left, y1 - top)
        rgba = _cutout(crop, box, radius=(x1 - x0) * 0.25, gain=2.4)

        # numeral = the saturated ember strokes inside the face (the face itself is neutral black)
        rch, bch = crop[..., 0], crop[..., 2]
        warm = np.clip((rch - bch - 14) / 120.0, 0, 1)
        bw, bh = box[2] - box[0], box[3] - box[1]
        face = np.zeros_like(warm)
        fx0, fy0 = int(box[0] + bw * 0.12), int(box[1] + bh * 0.16)
        fx1, fy1 = int(box[2] - bw * 0.12), int(box[3] - bh * 0.12)
        face[fy0:fy1, fx0:fx1] = 1
        glyph = (warm * face * 255).astype(np.uint8)
        g = np.zeros((CANVAS, CANVAS, 4), np.uint8)
        g[..., :3] = 255
        g[..., 3] = glyph
        Image.fromarray(g, "RGBA").save(OUT / f"glyph_{n}.png")

        if n == 1 and not base_written:
            # paint the numeral out: normalised blur of the face without it
            hole = np.asarray(Image.fromarray(glyph).filter(ImageFilter.MaxFilter(13))).astype(np.float32) / 255
            keep = (1 - np.clip(hole * 8, 0, 1)) * face
            rgb = rgba[..., :3].astype(np.float32)
            # the face is a smooth vertical gradient: fill each row with its own clean mean, softened
            rows = (rgb * keep[..., None]).sum(1) / np.maximum(keep.sum(1), 1e-3)[:, None]
            fill = _blur(np.repeat(rows[:, None, :], CANVAS, axis=1), r=3)
            mix = np.clip(hole * 8, 0, 1)[..., None] * face[..., None]
            rgba[..., :3] = (rgb * (1 - mix) + fill * mix).astype(np.uint8)
            Image.fromarray(rgba, "RGBA").save(OUT / "base.png")
            base_written = True
        print(f"badge {n}: rim {box} ")


def build_emblem() -> None:
    src = np.asarray(Image.open(EMBLEM_SRC).convert("RGB")).astype(np.float32)
    x0, y0, x1, y1 = _bbox(src.max(axis=2))
    pad = 28
    crop = src[y0 - pad:y1 + pad + 1, x0 - pad:x1 + pad + 1]
    side = max(crop.shape[:2])
    sq = np.zeros((side, side, 3), np.float32)
    oy, ox = (side - crop.shape[0]) // 2, (side - crop.shape[1]) // 2
    sq[oy:oy + crop.shape[0], ox:ox + crop.shape[1]] = crop
    box = (pad + ox, pad + oy, pad + ox + (x1 - x0), pad + oy + (y1 - y0))
    rgba = _cutout(sq, box, radius=(x1 - x0) * 0.2, gain=2.0)
    old = EMBLEM_OUT.with_name("studio_emblem_v1.png")
    if EMBLEM_OUT.is_file() and not old.is_file():
        shutil.copy2(EMBLEM_OUT, old)
    Image.fromarray(rgba, "RGBA").resize((512, 512), Image.LANCZOS).save(EMBLEM_OUT)
    print(f"emblem: {EMBLEM_OUT} (rim {box}, side {side})")


if __name__ == "__main__":
    import sys

    build_badges()
    if "--emblem" in sys.argv:      # opt-in: the owner kept the original emblem (2026-12-04)
        build_emblem()
