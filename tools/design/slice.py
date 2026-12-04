"""Cut real Codex pixels out of a component sheet into clean, stretchable 9-slice frames.

    python tools/design/slice.py

For every element listed in SPEC it:
  1. refines the element's bounds on the sheet (rim edges),
  2. finds the "content" (placeholder text bars, icons, dots) inside the face and drops it, keeping
     only clean left/right caps; a cap that is not clean is replaced by the mirrored opposite cap,
  3. keeps a halo pad around the element so the glow comes along,
  4. turns the near-black sheet background into transparency (inside the shape: opaque; outside:
     alpha recovered from the glow's brightness), so frames sit on any surface.

Output: qml/Studio/skin/<name>.png plus qml/Studio/skin/skin.js with each frame's geometry.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
SHEETS = ROOT / "assets" / "brand" / "sheets"
OUT = ROOT / "qml" / "Studio" / "skin"
BG = (8, 6, 8)
PAD_X, PAD_Y = 24, 24

# Clean Codex sheets (empty elements on flat black). name -> (sheet, element index from detect.py)
SPEC = {
    "primary": ("frames_controls", 0), "primary_hover": ("frames_controls", 1),
    "primary_pressed": ("frames_controls", 2), "primary_off": ("frames_controls", 3),
    "glass": ("frames_controls", 4), "glass_hover": ("frames_controls", 5),
    "glass_pressed": ("frames_controls", 6), "glass_off": ("frames_controls", 7),
    "tile": ("frames_controls", 8), "tile_hover": ("frames_controls", 9),
    "tile_pressed": ("frames_controls", 10), "tile_off": ("frames_controls", 11),
    "pill": ("frames_controls", 12), "pill_amber": ("frames_controls", 13),
    "pill_green": ("frames_controls", 14), "pill_warm": ("frames_controls", 15),
    "chip": ("frames_controls", 16), "chip_b": ("frames_controls", 17), "chip_c": ("frames_controls", 18),
    "square": ("frames_controls", 19),
    "card": ("frames_surfaces", 0), "card_best": ("frames_surfaces", 1), "card_hover": ("frames_surfaces", 2),
    "avatar_silver": ("frames_surfaces", 3), "avatar_gold": ("frames_surfaces", 4), "avatar_ember": ("frames_surfaces", 5),
    "banner": ("frames_surfaces", 6), "header": ("frames_surfaces", 7), "floatbar": ("frames_surfaces", 8),
}


def measure_radius(lum: Image.Image, x: int, y: int, w: int, h: int) -> float:
    """Corner radius from the rim: rows down from the top until the rim reaches the left edge."""
    edge_col = [lum.getpixel((x + 1, j)) for j in range(y, y + h)]
    rim = max(edge_col[h // 3: 2 * h // 3])            # rim brightness on the straight left side
    for k in range(0, h // 2):
        if lum.getpixel((x + 1, y + k)) >= rim * 0.6:
            return float(max(4, k))
    return h / 2


def shape_mask(size: tuple[int, int], box: tuple[float, float, float, float], r: float) -> Image.Image:
    m = Image.new("L", (size[0] * 4, size[1] * 4), 0)
    ImageDraw.Draw(m).rounded_rectangle(tuple(v * 4 for v in box), radius=r * 4, fill=255)
    return m.resize(size, Image.LANCZOS)


def erase_content(region: Image.Image, x0: int, y0: int, w: int, h: int, r: float) -> Image.Image:
    """Replace placeholder bars / icons / dots inside the face with that row's own face colour.

    Content is always brighter or more saturated than the glass behind it, so each row's face colour
    is estimated from its darkest, least-saturated 40% of pixels (robust even when content covers
    most of the row), and anything clearly above that is treated as content.
    """
    inner = shape_mask(region.size, (x0 + 4, y0 + 4, x0 + w - 5, y0 + h - 5), max(1, r - 4)).load()
    px = region.load()
    sat = lambda p: max(p) - min(p)
    lumf = lambda p: (p[0] * 299 + p[1] * 587 + p[2] * 114) // 1000
    hit = Image.new("L", region.size, 0)
    hp = hit.load()
    fills: dict[int, tuple[int, int, int]] = {}
    for j in range(y0 + int(h * 0.18), y0 + int(h * 0.82)):
        mx = int(max(14, r * 0.6))                # keep the inner rim highlight out of the content test
        cols = [i for i in range(x0 + mx, x0 + w - mx) if inner[i, j] == 255]
        if len(cols) < 8:
            continue
        ranked = sorted(cols, key=lambda i: lumf(px[i, j]) + sat(px[i, j]) // 2)
        base = ranked[: max(4, len(ranked) * 2 // 5)]
        base_lum = sorted(lumf(px[i, j]) for i in base)[len(base) // 2]
        base_sat = sorted(sat(px[i, j]) for i in base)[len(base) // 2]
        fills[j] = px[base[len(base) // 2], j]
        for i in cols:
            q = px[i, j]
            if lumf(q) > base_lum + 22 or sat(q) > base_sat + 55:
                hp[i, j] = 255
    hit = hit.filter(ImageFilter.MaxFilter(9))
    hp = hit.load()
    out = region.copy()
    op = out.load()
    for j, fill in fills.items():
        # face colour drifts slowly left->right: blend the row's fill with the nearest clean pixel on each side
        for i in range(region.width):
            if hp[i, j] and inner[i, j]:
                op[i, j] = fill
    return _soften(out, hit, inner, region.size)


def _soften(img: Image.Image, hit: Image.Image, inner, size) -> Image.Image:
    """Blur only inside the patched areas so the fill blends into the surrounding glass."""
    m = Image.new("L", size, 0)
    mp, hp = m.load(), hit.load()
    for j in range(size[1]):
        for i in range(size[0]):
            if hp[i, j] and inner[i, j]:
                mp[i, j] = 255
    blurred = img.filter(ImageFilter.GaussianBlur(3))
    return Image.composite(blurred, img, m.filter(ImageFilter.GaussianBlur(2)))


def unblend(region: Image.Image, mask: Image.Image) -> Image.Image:
    """Opaque inside the shape; outside, recover alpha from brightness over the black sheet."""
    px = region.load()
    out = Image.new("RGBA", region.size)
    o = out.load()
    m = mask.load()
    for j in range(region.height):
        for i in range(region.width):
            r, g, b = px[i, j]
            if m[i, j] >= 250:
                o[i, j] = (r, g, b, 255)
                continue
            rr, gg, bb = max(0, r - BG[0]), max(0, g - BG[1]), max(0, b - BG[2])
            a = max(rr, gg, bb)
            inside = m[i, j]
            if a == 0 and inside == 0:
                o[i, j] = (0, 0, 0, 0)
                continue
            if inside:
                k = inside / 255.0       # antialiased shape edge: blend the two models
                a2 = int(a * (1 - k) + 255 * k)
                o[i, j] = (r, g, b, a2)
            else:
                o[i, j] = (min(255, rr * 255 // a), min(255, gg * 255 // a), min(255, bb * 255 // a), a)
    return out


def build(name: str, sheet: str, index: int, boxes: dict) -> dict:
    rgb = Image.open(SHEETS / f"{sheet}.png").convert("RGB")
    x, y, w, h = boxes[sheet][index]
    lum = rgb.convert("L")
    r = min(measure_radius(lum, x, y, w, h), h / 2, w / 2)
    if name.startswith("pill"):
        r = h / 2                                   # capsules: the rim test under-reads full rounds
    region = rgb.crop((x - PAD_X, y - PAD_Y, x + w + PAD_X, y + h + PAD_Y))
    mask = shape_mask(region.size, (PAD_X + 1.5, PAD_Y + 1.5, PAD_X + w - 1.5, PAD_Y + h - 1.5), r)
    rgba = unblend(region, mask)
    OUT.mkdir(parents=True, exist_ok=True)
    rgba.save(OUT / f"{name}.png", optimize=True)
    cap = int(min(r + 10, w / 2 - 2, h / 2 - 2))      # past the rounded corner; the rest stretches
    return {"w": region.width, "h": region.height, "padX": PAD_X, "padY": PAD_Y,
            "faceW": w, "faceH": h, "capX": PAD_X + cap, "capY": PAD_Y + cap, "radius": round(r, 1)}


def main() -> None:
    from detect import detect
    boxes = {sh: detect(SHEETS / f"{sh}.png") for sh in {v[0] for v in SPEC.values()}}
    for old in OUT.glob("*.png"):
        old.unlink()
    meta = {n: build(n, sh, i, boxes) for n, (sh, i) in SPEC.items()}
    js = "// generated by tools/design/slice.py — geometry of each Codex frame in qml/Studio/skin\n.pragma library\nvar frames = " + json.dumps(meta, indent=1) + ";\n"
    (OUT / "skin.js").write_text(js, encoding="utf-8")
    for n, m in meta.items():
        print(f"{n:16s} {m['w']}x{m['h']}  face {m['faceW']}x{m['faceH']}  cap {m['capX']},{m['capY']}  r {m['radius']}")


if __name__ == "__main__":
    main()
