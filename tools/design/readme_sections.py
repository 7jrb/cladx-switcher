"""Build the README section headers as pure SVG in the Cladx Switcher identity.

Each header is a 1200 x 132 dark glass card (the app's card material, so it reads the same on
GitHub's light and dark pages) with the section's own line icon on the left, the title in the wordmark style
(thmanyah sans Bold in ivory, then Light in champagne) and the section number on the right.

The text is shaped with HarfBuzz (kerning included) and written as vector outlines, so the brand
font shows everywhere without loading any font, and the SVG stays crisp at every width.

    python tools/design/readme_sections.py OUT_DIR "01|Every account|at a glance|rings=glance" ...
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

W, H = 1200, 132
TITLE = 46            # section title size in SVG units (~34 px at a 900 px column)
INDEX = 26
INK, CHAMPAGNE, FAINT = "#F4E6D2", "#D8B98A", "#6B6259"
EMBER_TOP, EMBER_BOTTOM, EMBER_RIM = "#F08A5D", "#B9532F", "#E97851"


def _font_file(prefix: str) -> str:
    """Installed font file from the Fonts registry keys (LOCALAPPDATA can be redirected inside an
    isolated account profile, so a folder guess is not enough)."""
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


class _Face:
    def __init__(self, prefix: str):
        path = _font_file(prefix)
        self.tt = TTFont(path)
        self.glyphs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.upm = self.tt["head"].unitsPerEm
        blob = hb.Blob.from_file_path(path)
        self.font = hb.Font(hb.Face(blob))

    def path(self, text: str, size: float, x: float, baseline: float) -> tuple[str, float]:
        """SVG path data for `text` with its left edge at x; returns (d, advance width)."""
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf, {"kern": True, "liga": True})
        k = size / self.upm
        pen = SVGPathPen(self.glyphs)
        cursor = 0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            gx, gy = x + (cursor + pos.x_offset) * k, baseline - pos.y_offset * k
            self.glyphs[self.order[info.codepoint]].draw(TransformPen(pen, (k, 0, 0, -k, gx, gy)))
            cursor += pos.x_advance
        return pen.getCommands(), cursor * k


# Line icons: the app's own set (svg_icons.py, 24-unit grid) plus two drawn for the README.
_EXTRA_ICONS = {
    "rings": '<circle cx="12" cy="12" r="9" opacity="0.35"/><path d="M12 3a9 9 0 0 1 8.2 12.7"/>'
             '<circle cx="12" cy="12" r="4.5" opacity="0.35"/><path d="M12 7.5a4.5 4.5 0 0 1 4.5 4.5"/>',
    "coins": '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.66 3.13 3 7 3s7-1.34 7-3V6"/>'
             '<path d="M5 12v6c0 1.66 3.13 3 7 3s7-1.34 7-3v-6"/>',
}


def _icon_paths(name: str) -> str:
    if name in _EXTRA_ICONS:
        return _EXTRA_ICONS[name]
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))
    import svg_icons

    return svg_icons._PATHS[name]


def _emblem(x: float, y: float, s: float, icon: str) -> str:
    """A glass tile with an ember rim, holding the section's line icon in champagne-to-ember."""
    k = s * 0.6 / 24
    ox, oy = x + (s - 24 * k) / 2, y + (s - 24 * k) / 2
    return (f'<g id="icon">'
            f'<rect x="{x}" y="{y:.1f}" width="{s}" height="{s}" rx="{s * 0.28:.1f}" fill="url(#tile)" '
            f'stroke="url(#rim)" stroke-width="1.6"/>'
            f'<g transform="translate({ox:.2f} {oy:.2f}) scale({k:.4f})" fill="none" stroke="url(#glyph)" '
            f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{_icon_paths(icon)}</g>'
            f'</g>')


def build(index: str, bold: str, light: str, icon: str, out: Path) -> Path:
    fb, fl = _Face("thmanyah sans bold"), _Face("thmanyah sans light")
    emblem_size = 60
    tx = 56 + emblem_size + 30
    baseline = H / 2 + TITLE * 0.34
    d_bold, wb = fb.path(bold, TITLE, tx, baseline)
    gap = TITLE * 0.26 if light else 0
    d_light, _ = fl.path(light, TITLE, tx + wb + gap, baseline) if light else ("", 0)
    d_idx, wi = fl.path(index, INDEX, 0, 0)
    d_idx, _ = fl.path(index, INDEX, W - 56 - wi, H / 2 + INDEX * 0.34)
    title = f"{bold} {light}".strip()

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t d">
  <title id="t">{title}</title>
  <desc id="d">Cladx Switcher section {index}: {title}</desc>
  <defs>
    <linearGradient id="glass" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#1A1718"/><stop offset="0.55" stop-color="#131113"/><stop offset="1" stop-color="#0E0C0E"/>
    </linearGradient>
    <linearGradient id="edge" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#E97851" stop-opacity="0"/><stop offset="0.18" stop-color="#E97851" stop-opacity="0.55"/>
      <stop offset="0.5" stop-color="#D8B98A" stop-opacity="0.35"/><stop offset="1" stop-color="#D8B98A" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="ink" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#FBF3E6"/><stop offset="1" stop-color="{INK}"/>
    </linearGradient>
    <linearGradient id="tile" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#231D1C"/><stop offset="1" stop-color="#110E0F"/>
    </linearGradient>
    <linearGradient id="rim" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{EMBER_RIM}"/><stop offset="1" stop-color="{EMBER_RIM}" stop-opacity="0.25"/>
    </linearGradient>
    <linearGradient id="ember" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{EMBER_TOP}"/><stop offset="1" stop-color="{EMBER_BOTTOM}"/>
    </linearGradient>
    <linearGradient id="glyph" x1="0" y1="2" x2="0" y2="22" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#F4E6D2"/><stop offset="1" stop-color="{EMBER_RIM}"/>
    </linearGradient>
    <linearGradient id="ivory" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#FBF0DC"/><stop offset="1" stop-color="#D9BD92"/>
    </linearGradient>
  </defs>
  <rect width="{W}" height="{H}" rx="22" fill="url(#glass)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="21.5" fill="none" stroke="#FFFFFF" stroke-opacity="0.06"/>
  <rect x="40" y="0" width="{W - 80}" height="1.4" fill="url(#edge)"/>
  {_emblem(56, (H - emblem_size) / 2, emblem_size, icon)}
  <g id="title">
    <path d="{d_bold}" fill="url(#ink)"/>
    <path d="{d_light}" fill="{CHAMPAGNE}"/>
  </g>
  <path id="index" d="{d_idx}" fill="{FAINT}"/>
</svg>
'''
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    out_dir = Path(argv[0])
    for item in argv[1:]:
        spec, _, slug = item.rpartition("=")
        index, bold, light, icon = (spec.split("|") + ["", "", ""])[:4]
        path = build(index.strip(), bold.strip(), light.strip(), icon.strip() or "sparkle",
                     out_dir / f"section-{slug}.svg")
        print(f"{path.name}: {path.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
