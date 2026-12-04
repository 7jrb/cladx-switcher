"""Render the README section headings as crisp transparent PNGs in the app's wordmark style.

Like the "Cladx Switcher" wordmark: the first words in thmanyah sans Bold, warm ivory with a
light gold fall-off; the rest in thmanyah sans Light, champagne. Drawn from the font itself (no
image model), at 3x, same size and baseline for every heading, nothing behind the letters.

    python tools/design/readme_headers.py OUT_DIR "Every account|at a glance=glance" ...

"|" splits the bold part from the light part.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

SCALE = 3                       # drawn at 3x, shown at 1x: sharp on any screen
SIZE = 34 * SCALE               # display font size 34 px
PAD_X, PAD_Y = 6 * SCALE, 6 * SCALE
IVORY = ((0xFB, 0xF3, 0xE6), (0xF4, 0xE6, 0xD2), (0xE2, 0xC6, 0x9C))   # Theme ink -> wordmark -> gold
CHAMPAGNE = ((0xE6, 0xCD, 0xA4), (0xD8, 0xB9, 0x8A), (0xC2, 0x9C, 0x6A))
GLOW = (0xE9, 0x78, 0x51)       # Theme.emberRim, barely there
GLOW_ALPHA = 0.16


def _font_file(prefix: str) -> str:
    """Find the installed file through the Fonts registry keys (LOCALAPPDATA can be redirected
    inside an isolated account profile, so a folder guess is not enough)."""
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            key = winreg.OpenKey(root, r"Software\Microsoft\Windows NT\CurrentVersion\Fonts")
        except OSError:
            continue
        with key:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                i += 1
                if name.lower().startswith(prefix):
                    path = Path(value if os.path.isabs(value) else Path("C:/Windows/Fonts") / value)
                    if path.is_file():
                        return str(path)
    raise SystemExit(f"Font '{prefix}' is not installed.")


def _gradient(size: tuple[int, int], stops, top: int, bottom: int) -> Image.Image:
    w, h = size
    col = Image.new("RGB", (1, h))
    for y in range(h):
        t = min(max((y - top) / max(bottom - top, 1), 0.0), 1.0)
        a, b, u = (stops[0], stops[1], t / 0.5) if t < 0.5 else (stops[1], stops[2], (t - 0.5) / 0.5)
        col.putpixel((0, y), tuple(round(a[i] + (b[i] - a[i]) * u) for i in range(3)))
    return col.resize((w, h))


def render(bold: str, light: str, out: Path) -> Path:
    fb = ImageFont.truetype(_font_file("thmanyah sans bold"), SIZE)
    fl = ImageFont.truetype(_font_file("thmanyah sans light"), SIZE)
    ascent = max(fb.getmetrics()[0], fl.getmetrics()[0])
    descent = max(fb.getmetrics()[1], fl.getmetrics()[1])
    gap = round(SIZE * 0.27) if bold and light else 0
    wb = round(fb.getlength(bold)) if bold else 0
    wl = round(fl.getlength(light)) if light else 0
    w, h = wb + gap + wl + 2 * PAD_X, ascent + descent + 2 * PAD_Y

    mb, ml = Image.new("L", (w, h), 0), Image.new("L", (w, h), 0)
    if bold:
        ImageDraw.Draw(mb).text((PAD_X, PAD_Y + ascent), bold, font=fb, fill=255, anchor="ls")
    if light:
        ImageDraw.Draw(ml).text((PAD_X + wb + gap, PAD_Y + ascent), light, font=fl, fill=255, anchor="ls")

    cap_top, base = PAD_Y + ascent - round(SIZE * 0.72), PAD_Y + ascent
    img = Image.new("RGBA", (w, h), GLOW + (0,))
    mask = ImageChops.lighter(mb, ml)
    img.putalpha(mask.filter(ImageFilter.GaussianBlur(6 * SCALE)).point(lambda v: round(v * GLOW_ALPHA)))
    for m, stops in ((mb, IVORY), (ml, CHAMPAGNE)):
        layer = _gradient((w, h), stops, cap_top, base).convert("RGBA")
        layer.putalpha(m)
        img = Image.alpha_composite(img, layer)

    bbox = img.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox()   # trim empty glow
    if bbox:
        l, t, r, b = bbox
        img = img.crop((max(l - SCALE, 0), 0, min(r + SCALE, w), h))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    out_dir = Path(argv[0])
    for item in argv[1:]:
        text, _, slug = item.rpartition("=") if "=" in item else (item, "", "")
        bold, _, light = text.partition("|")
        path = render(bold.strip(), light.strip(), out_dir / f"{slug or text.replace('|', ' ').lower().replace(' ', '-')}.png")
        w, h = Image.open(path).size
        print(f"{path.name}: {round(w / SCALE)}x{round(h / SCALE)} (display)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
