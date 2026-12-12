# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Windows taskbar identity (AppUserModelID) and colored icon helpers."""
from __future__ import annotations

import ctypes
import hashlib
import os
import re
import struct
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen

import engine
import paths

_TAGGER_CS = r'''
using System;
using System.Runtime.InteropServices;

internal static class Program
{
    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    private struct PropertyKey
    {
        public Guid FormatId;
        public uint PropertyId;
        public PropertyKey(Guid fmt, uint pid) { FormatId = fmt; PropertyId = pid; }
    }

    [StructLayout(LayoutKind.Explicit)]
    private struct PropVariant
    {
        [FieldOffset(0)] public ushort Type;
        [FieldOffset(8)] public IntPtr Value;
        [FieldOffset(16)] public IntPtr Reserved;
    }

    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IPropertyStore
    {
        [PreserveSig] int GetCount(out uint count);
        [PreserveSig] int GetAt(uint index, out PropertyKey key);
        [PreserveSig] int GetValue(ref PropertyKey key, out PropVariant value);
        [PreserveSig] int SetValue(ref PropertyKey key, ref PropVariant value);
        [PreserveSig] int Commit();
    }

    [DllImport("shell32.dll")]
    private static extern int SHGetPropertyStoreForWindow(IntPtr hwnd, ref Guid iid, out IPropertyStore store);

    [DllImport("ole32.dll")]
    private static extern int PropVariantClear(ref PropVariant value);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr LoadImageW(IntPtr hInst, string name, uint type, int cx, int cy, uint flags);

    [DllImport("user32.dll")]
    private static extern IntPtr SendMessageW(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern int GetSystemMetrics(int nIndex);

    private static readonly Guid FormatAppUserModel = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");

    private static void SetProp(IPropertyStore store, uint propId, string text)
    {
        var key = new PropertyKey(FormatAppUserModel, propId);
        var pv = new PropVariant { Type = 31, Value = Marshal.StringToCoTaskMemUni(text) };
        int hr = store.SetValue(ref key, ref pv);
        PropVariantClear(ref pv);
        if (hr != 0) Marshal.ThrowExceptionForHR(hr);
    }

    private static int Main(string[] args)
    {
        if (args.Length < 4) return 2;
        long hwndVal;
        if (!long.TryParse(args[0], out hwndVal) || hwndVal == 0) return 2;
        var hwnd = new IntPtr(hwndVal);
        string aumid = args[1];
        string displayName = args[2];
        string iconPath = args[3];
        string relaunchCmd = args.Length >= 5 ? args[4] : "";

        try
        {
            var iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
            IPropertyStore store;
            if (SHGetPropertyStoreForWindow(hwnd, ref iid, out store) == 0 && store != null)
            {
                try
                {
                    SetProp(store, 5, aumid);
                    if (!string.IsNullOrEmpty(displayName)) SetProp(store, 4, displayName);
                    if (!string.IsNullOrEmpty(iconPath)) SetProp(store, 3, iconPath + ",0");
                    if (!string.IsNullOrEmpty(relaunchCmd)) SetProp(store, 2, relaunchCmd);
                    store.Commit();
                }
                finally
                {
                    Marshal.ReleaseComObject(store);
                }
            }
            if (!string.IsNullOrEmpty(iconPath) && System.IO.File.Exists(iconPath))
            {
                IntPtr big = LoadImageW(IntPtr.Zero, iconPath, 1, GetSystemMetrics(11), GetSystemMetrics(12), 0x10);
                IntPtr small = LoadImageW(IntPtr.Zero, iconPath, 1, GetSystemMetrics(49), GetSystemMetrics(50), 0x10);
                if (big != IntPtr.Zero) SendMessageW(hwnd, 0x80, (IntPtr)1, big);
                if (small != IntPtr.Zero) SendMessageW(hwnd, 0x80, (IntPtr)0, small);
            }
            return 0;
        }
        catch
        {
            return 1;
        }
    }
}
'''

_CSC_PATH = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")

CLAUDE_COLOR = "#D97757"   # Main keeps Claude's own terracotta icon

# Account themes. Each one is a Codex-made tile on the studio emblem (assets/themes/<name>.png):
# the vault in the theme colour, the mark in the contrasting one. The hex is the accent the cards
# use for that theme. A new account takes the first one no other account has (studio_core.
# suggest_new_profile_color), so with up to twelve accounts no two look alike. The last six are
# two-colour gradients: twelve single colours could not all stay apart at 24 px on the taskbar.
THEMES: tuple[tuple[str, str], ...] = (
    ("blue", "#2563EB"),
    ("red", "#DC2626"),
    ("purple", "#7C3AED"),
    ("green", "#10B981"),
    ("black", "#52525B"),
    ("white", "#E4E4E7"),
    # two-colour gradients: next to the one-colour six they stay apart even at taskbar size
    ("sunset", "#F97316"),       # orange to pink
    ("lagoon", "#06B6D4"),       # cyan to lime
    ("cosmic", "#D946EF"),       # blue to fuchsia
    ("aurora", "#14B8A6"),       # green to violet
    ("flame", "#F59E0B"),        # red to gold
    ("candy", "#EC4899"),        # pink to cyan
)
# The first six, from before there were more. An account never changes its look by itself: one
# with no saved colour keeps the theme its number gave it among these, and an older free-form
# colour still snaps to the nearest of these (an exact theme colour is always that theme).
LEGACY_THEMES = THEMES[:6]

PROFILE_PALETTE = [CLAUDE_COLOR] + [hx for _, hx in THEMES]


def _normalize_color(hex_color: str | None) -> str:
    if isinstance(hex_color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", hex_color.strip()):
        return hex_color.strip().upper()
    return THEMES[0][1]


def default_color_for_name(name: str) -> str:
    digest = hashlib.sha256(name.encode("utf-8")).digest()
    return PROFILE_PALETTE[1 + (digest[0] % (len(PROFILE_PALETTE) - 1))]


def _tagger_paths() -> tuple[Path, Path]:
    return engine.RUNTIME_DIR / "WindowTagger.exe", engine.RUNTIME_DIR / "WindowTagger.cs"


def ensure_tagger_exe() -> Path | None:
    """Compile the tiny Win32 AUMID stamper once using Windows' built-in .NET compiler."""
    tagger_exe, tagger_src = _tagger_paths()
    if tagger_exe.is_file():
        return tagger_exe
    if not _CSC_PATH.is_file():
        return None
    engine.RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    tagger_src.write_text(_TAGGER_CS, encoding="utf-8")
    try:
        res = subprocess.run(
            [
                str(_CSC_PATH),
                "/nologo",
                "/target:winexe",
                "/platform:x64",
                "/optimize+",
                f"/out:{tagger_exe}",
                str(tagger_src),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=engine.NO_WINDOW,
        )
        if res.returncode == 0 and tagger_exe.is_file():
            return tagger_exe
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _encode_png_ico(images: list[tuple[int, bytes]]) -> bytes:
    """Build a valid multi-resolution PNG-backed .ico file."""
    count = len(images)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = []
    payloads = []
    for size, png_bytes in images:
        dim = 0 if size >= 256 else size
        entry = struct.pack(
            "<BBBBHHII",
            dim,
            dim,
            0,
            0,
            1,
            32,
            len(png_bytes),
            offset,
        )
        entries.append(entry)
        payloads.append(png_bytes)
        offset += len(png_bytes)
    return header + b"".join(entries) + b"".join(payloads)


def _find_claude_asset_png() -> Path | None:
    exe = engine.find_app_exe(app=engine.CLAUDE)
    if exe is None:
        return None
    assets = exe.parent.parent / "assets"
    for name in (
        "Square44x44Logo.targetsize-256.png",
        "Square150x150Logo.scale-200.png",
        "StoreLogo.scale-200.png",
        "Square44x44Logo.png",
    ):
        cand = assets / name
        if cand.is_file():
            return cand
    return None


THEME_DIR = paths.RESOURCES / "assets" / "themes"


def theme_for_color(hex_color: str | None) -> str:
    """The theme of `hex_color`: the one with exactly that accent, else (an older free-form
    colour) the nearest of LEGACY_THEMES, so no existing account moves to a newer theme."""
    norm = _normalize_color(hex_color)
    for name, hx in THEMES:
        if hx.upper() == norm:
            return name
    c = QColor(norm)
    best, best_d = THEMES[0][0], None
    for name, hx in LEGACY_THEMES:
        t = QColor(hx)
        d = (c.red() - t.red()) ** 2 + (c.green() - t.green()) ** 2 + (c.blue() - t.blue()) ** 2
        if best_d is None or d < best_d:
            best, best_d = name, d
    return best


def theme_color(name: str) -> str:
    return dict(THEMES).get(name, THEMES[0][1])


def theme_png(name: str) -> Path | None:
    path = THEME_DIR / f"{name}.png"
    return path if path.is_file() else None


def _downscale(img: QImage, size: int) -> QImage:
    """Halve step by step before the last smooth scale, so 16-48px icons stay crisp."""
    while img.width() >= size * 2:
        img = img.scaled(img.width() // 2, img.height() // 2,
                         Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return img.scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def badge_text(name: str) -> str:
    """Two letters that stand for an account on its taskbar icon: "Work Team" -> "WT",
    "NightShift" -> "NS", "Max6" -> "M6", "Meridian" -> "Me", "dana7@example.com" -> "D7"."""
    name = str(name or "").strip().split("@")[0]
    words = [w for w in re.split(r"[\s_.\-]+", name) if w]
    if not words:
        return ""
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    word = words[0]
    if len(word) == 1:
        return word.upper()
    upper = next((c for c in word[1:] if c.isupper()), "")
    if upper:
        return word[0].upper() + upper
    digit = next((c for c in word[1:] if c.isdigit()), "")
    if digit:
        return word[0].upper() + digit
    return word[0].upper() + word[1].lower()


def _paint_badge(img: QImage, text: str) -> None:
    """The account's letters in a small dark pill on the top corner of the logo, with a thin
    light ring so it reads on every theme colour. Up to 24 px (title bar, small taskbar) one
    letter in a round badge, as two would be too small to read."""
    size = img.width()
    if not text or size < 16:
        return
    one = size <= 24
    text = text[:1] if one else text
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    font = QFont()
    font.setWeight(QFont.Weight.DemiBold)
    font.setPixelSize(max(7, round(size * (0.36 if one else 0.26))))
    painter.setFont(font)
    h = max(9.0, size * (0.46 if one else 0.36))
    w = h if one else min(size * 0.8, max(h, QFontMetrics(font).horizontalAdvance(text) + size * 0.16))
    rect = QRectF(size - w, 0, w, h)
    ring = max(1.0, size / 40)
    painter.setPen(QPen(QColor(255, 255, 255, 205), ring))
    painter.setBrush(QColor(18, 14, 16, 235))
    painter.drawRoundedRect(rect.adjusted(ring / 2, ring / 2, -ring / 2, -ring / 2), h / 2, h / 2)
    painter.setPen(QColor("#FFFFFF"))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    painter.end()


PICTURE_SIZE = 256


def make_picture_tile(source: Path, out_path: Path, size: int = PICTURE_SIZE) -> Path:
    """An account's own picture as a tile like the theme ones: the middle square of `source`,
    with the same margin and rounded corners, saved as a PNG. ValueError when it is not a picture,
    OSError when it cannot be written."""
    img = QImage(str(source))
    if img.isNull() or img.width() < 8 or img.height() < 8:
        raise ValueError(f"not a picture: {source.name}")
    side = min(img.width(), img.height())
    img = img.copy((img.width() - side) // 2, (img.height() - side) // 2, side, side)
    img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    margin = round(size * 0.05)
    inner = size - 2 * margin
    canvas = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    clip = QPainterPath()
    clip.addRoundedRect(margin, margin, inner, inner, inner * 0.23, inner * 0.23)
    painter.setClipPath(clip)
    painter.drawImage(margin, margin, _downscale(img, inner) if side > inner else
                      img.scaled(inner, inner, Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation))
    painter.end()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp.png")
    if not canvas.save(str(tmp), "PNG"):
        raise OSError(f"could not write {tmp}")
    os.replace(tmp, out_path)
    return out_path


def generate_profile_icon(name: str, color_hex: str | None, out_path: Path, theme: str | None = None,
                          art: Path | None = None, badge: str = "") -> Path:
    """Create a profile's .ico without modifying Claude's files.

    With `art` (the account's own picture) or `theme` (and its art present) the icon is that
    tile; otherwise a coloured tile with the Claude mark (or the name's first letter). `badge`
    (badge_text) is drawn on every frame, so the taskbar tells the accounts apart by name.
    """
    art = art or (theme_png(theme) if theme else None)
    source = QImage(str(art)) if art else QImage()
    if not source.isNull():
        from PySide6.QtCore import QBuffer, QIODevice

        source = source.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        frames: list[tuple[int, bytes]] = []
        for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
            frame = _downscale(source, size).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            _paint_badge(frame, badge)
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            frame.save(buf, "PNG")
            frames.append((size, bytes(buf.data())))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(_encode_png_ico(frames))
        return out_path
    color = QColor(_normalize_color(color_hex))
    base_png = _find_claude_asset_png()
    base_img = QImage(str(base_png)) if base_png else QImage()
    letter = (name.strip()[:1] or "C").upper()

    frames: list[tuple[int, bytes]] = []
    from PySide6.QtCore import QBuffer, QIODevice

    for size in (16, 32, 48, 64):
        canvas = QImage(size, size, QImage.Format.Format_ARGB32)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        margin = max(1, size // 16)
        clip = QPainterPath()
        clip.addRoundedRect(margin, margin, size - 2 * margin, size - 2 * margin, size * 0.24, size * 0.24)
        painter.setClipPath(clip)

        if not base_img.isNull():
            painter.fillRect(0, 0, size, size, color)
            inset = max(2, int(size * 0.14))
            scaled = base_img.scaled(
                size - 2 * inset,
                size - 2 * inset,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawImage(inset, inset, scaled)
        else:
            painter.fillRect(0, 0, size, size, color)
            painter.setPen(QColor("#FFFFFF"))
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(max(9, int(size * 0.56)))
            painter.setFont(font)
            painter.drawText(canvas.rect(), Qt.AlignmentFlag.AlignCenter, letter)

        # Crisp colored ring + corner badge to distinguish taskbar icons at a glance
        painter.setClipping(False)
        pen = painter.pen()
        pen.setColor(color)
        pen.setWidth(max(2, size // 12))
        painter.setPen(pen)
        painter.drawRoundedRect(
            margin, margin, size - 2 * margin, size - 2 * margin, size * 0.24, size * 0.24
        )
        painter.end()
        _paint_badge(canvas, badge)

        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        canvas.save(buf, "PNG")
        frames.append((size, bytes(buf.data())))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(_encode_png_ico(frames))
    return out_path


def _safe_name(name: str, keep: str = "_-") -> str:
    """ASCII file/ID-safe form of a profile name. Non-ASCII names (Arabic, emoji...) would all
    collapse to "___", so they get a short hash and never share an icon or a taskbar group."""
    safe = "".join(c if (c.isascii() and c.isalnum()) or c in keep else "_" for c in name)[:40] or "Profile"
    if not name.isascii():
        safe += "-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return safe


def aumid_for_profile(name: str) -> str:
    return f"ClaudeAccountStudio.{_safe_name(name, '._-')}"


def profile_icon_path(name: str, look: str = "") -> Path:
    """The account's .ico. `look` names one version of its art: Windows caches a taskbar or
    shortcut icon by its file path, so a new colour written to the same path kept showing the
    old one (even after the window closed). A new look is a new file name, which it must read.
    A safe name never holds a ".", so "<name>.*.ico" are this account's files only."""
    return engine.RUNTIME_DIR / "icons" / (f"{_safe_name(name)}.{look}.ico" if look else f"{_safe_name(name)}.ico")


def refresh_shell_icons() -> None:
    """Tell Explorer that icons changed, so the taskbar and Start drop the copies it cached."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)   # SHCNE_ASSOCCHANGED, SHCNF_IDLIST
    except (AttributeError, OSError):
        pass


# --- Win32 prototypes -------------------------------------------------------- #
# Windows are stamped from several threads at once (one per account that opens). The prototypes are
# set up once, on this module's own DLL handles: assigning argtypes on the shared ctypes.windll
# functions at every call let one thread's freshly defined ICONINFO/GUID type replace another's
# mid-call ("expected LP_ICONINFO instance instead of pointer to ICONINFO"), and a function left
# without argtypes cut 64-bit handles down to a C int (DeleteObject: "int too long to convert").
_API = None
_API_LOCK = threading.Lock()
_STAMP_LOCK = threading.RLock()           # one window stamp at a time (also guards _ICON_HANDLES)


def _win_api() -> SimpleNamespace:
    global _API
    with _API_LOCK:
        if _API is not None:
            return _API
        import ctypes.wintypes as w

        class ICONINFO(ctypes.Structure):
            _fields_ = [("fIcon", w.BOOL), ("x", w.DWORD), ("y", w.DWORD), ("mask", w.HBITMAP), ("color", w.HBITMAP)]

        class GUID(ctypes.Structure):
            _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16),
                        ("d4", ctypes.c_ubyte * 8)]

        class PROPERTYKEY(ctypes.Structure):
            _fields_ = [("fmtid", GUID), ("pid", ctypes.c_uint32)]

        class PROPVARIANT(ctypes.Structure):
            _fields_ = [("vt", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("r2", ctypes.c_uint16),
                        ("r3", ctypes.c_uint16), ("ptr", ctypes.c_void_p), ("pad", ctypes.c_void_p)]

        user32, gdi32, shell32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("shell32")
        user32.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user32.SendMessageW.restype = w.LPARAM
        user32.GetIconInfo.argtypes = [w.HICON, ctypes.POINTER(ICONINFO)]
        user32.GetIconInfo.restype = w.BOOL
        user32.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
        user32.LoadImageW.restype = w.HANDLE
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int
        for_dpi = hasattr(user32, "GetSystemMetricsForDpi") and hasattr(user32, "GetDpiForWindow")
        if for_dpi:                                          # Windows 10 1607+
            user32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, w.UINT]
            user32.GetSystemMetricsForDpi.restype = ctypes.c_int
            user32.GetDpiForWindow.argtypes = [w.HWND]
            user32.GetDpiForWindow.restype = w.UINT
        gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
        gdi32.DeleteObject.restype = w.BOOL
        shell32.SHGetPropertyStoreForWindow.argtypes = [w.HWND, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
        shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
        _API = SimpleNamespace(user32=user32, gdi32=gdi32, shell32=shell32, for_dpi=for_dpi, ICONINFO=ICONINFO,
                               GUID=GUID, PROPERTYKEY=PROPERTYKEY, PROPVARIANT=PROPVARIANT)
        return _API


def _clear_dead_icons(hwnd: int) -> None:
    """Hand a window back its class icon when the icon it was given no longer exists.

    WindowTagger.exe (used until 2026-12) loaded icons in its own short-lived process and set
    them with WM_SETICON; they died with it, leaving taskbar buttons with a broken icon.
    """
    api = _win_api()
    for kind in (0, 1, 2):                                   # ICON_SMALL, ICON_BIG, ICON_SMALL2
        handle = api.user32.SendMessageW(hwnd, 0x7F, kind, 0)    # WM_GETICON
        if not handle:
            continue
        info = api.ICONINFO()
        if api.user32.GetIconInfo(handle, ctypes.byref(info)):
            for bmp in (info.mask, info.color):              # GetIconInfo hands back copies to free
                if bmp:
                    api.gdi32.DeleteObject(bmp)
        elif kind != 2:
            api.user32.SendMessageW(hwnd, 0x80, kind, 0)     # WM_SETICON NULL -> class icon


_ICON_HANDLES: dict[tuple[str, float, int], int] = {}


def _load_icon(path: Path, size: int) -> int:
    """HICON for `path` at `size` px, loaded once per file version and kept for the process life."""
    key = (str(path), path.stat().st_mtime, size)
    handle = _ICON_HANDLES.get(key)
    if handle is None:
        handle = _win_api().user32.LoadImageW(None, str(path), 1, size, size, 0x10) or 0   # IMAGE_ICON, LR_LOADFROMFILE
        _ICON_HANDLES[key] = handle
    return handle


def _set_window_icons(hwnd: int, icon_path: Path) -> None:
    api = _win_api()
    for kind, metric_x in ((1, 11), (0, 49)):               # ICON_BIG/SM_CXICON, ICON_SMALL/SM_CXSMICON
        if api.for_dpi:
            size = api.user32.GetSystemMetricsForDpi(metric_x, api.user32.GetDpiForWindow(hwnd) or 96)
        else:
            size = api.user32.GetSystemMetrics(metric_x)
        handle = _load_icon(icon_path, int(size))
        if handle:
            api.user32.SendMessageW(hwnd, 0x80, kind, handle)    # WM_SETICON


def stamp_window_identity(
    hwnd: int,
    profile_name: str,
    color_hex: str | None = None,
    relaunch_cmd: str = "",
    icon_path: Path | None = None,
) -> bool:
    """Give a profile window its own taskbar group, colored icon and relaunch command.

    Everything is done from this process. The icons are loaded here too and stay valid while
    this process runs (the studio lives in the tray); icons handed over by a short-lived
    helper die with it, which is what left blank taskbar buttons before. `icon_path` is the
    account's current icon (studio_core.ensure_profile_icon).
    """
    if os.name != "nt" or not hwnd:
        return False
    icon_path = icon_path or profile_icon_path(profile_name)
    with _STAMP_LOCK:
        if not icon_path.is_file():
            try:
                generate_profile_icon(profile_name, color_hex, icon_path)
            except Exception:
                pass
        try:
            _clear_dead_icons(hwnd)
            if icon_path.is_file():
                _set_window_icons(hwnd, icon_path)
        except (OSError, AttributeError, ctypes.ArgumentError):
            pass                            # the icon is cosmetic: the taskbar identity below matters more
        return stamp_own_window(
            hwnd,
            aumid_for_profile(profile_name),
            f"Claude — {profile_name}",
            str(icon_path) if icon_path.is_file() else "",
            relaunch_cmd,
        )


def _guid(api: SimpleNamespace, d1: int, d2: int, d3: int, *d4: int):
    return api.GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))


def stamp_own_window(hwnd: int, aumid: str, display_name: str, icon_path: str, relaunch_cmd: str) -> bool:
    """Set AppUserModel window properties on a window (any process), from this process.

    Unlike WindowTagger.exe this leaves the window's icons alone: icons that a helper process
    loads and hands over are destroyed when that process exits, which leaves the taskbar
    button with a dead icon (Windows then falls back to pythonw.exe's icon).
    """
    if os.name != "nt" or not hwnd:
        return False
    api = _win_api()
    iid_store = _guid(api, 0x886D8EEB, 0x8CF2, 0x4446, 0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99)
    fmt = _guid(api, 0x9F4C2855, 0x9F79, 0x4B39, 0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3)
    store = ctypes.c_void_p()
    with _STAMP_LOCK:
        if api.shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(iid_store), ctypes.byref(store)) != 0                 or not store:
            return False
        vtbl = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        proto = ctypes.WINFUNCTYPE
        set_value = proto(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(api.PROPERTYKEY),
                          ctypes.POINTER(api.PROPVARIANT))(vtbl[6])
        commit = proto(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
        release = proto(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
        ok = True
        try:
            # relaunch info first, the ID last (the shell reads the set when the ID changes)
            for pid, text in ((2, relaunch_cmd), (4, display_name), (3, f"{icon_path},0" if icon_path else ""),
                              (5, aumid)):
                if not text:
                    continue
                buf = ctypes.create_unicode_buffer(text)   # SetValue copies the string
                pv = api.PROPVARIANT(vt=31, ptr=ctypes.cast(buf, ctypes.c_void_p))
                ok = set_value(store, ctypes.byref(api.PROPERTYKEY(fmt, pid)), ctypes.byref(pv)) == 0 and ok
            commit(store)
        finally:
            release(store)
        return ok
