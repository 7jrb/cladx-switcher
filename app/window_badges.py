# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""A name tag on every account's Claude Desktop window, so two windows are never mixed up.

Each account window gets a small pill with the account's colour and name, in the middle of its
title bar (Claude keeps its menu on the left and the window buttons on the right). The tag is a
tiny window of the studio's own:

- clicks go through it to Claude (the title bar still drags the window),
- it is kept in the z-order just above its Claude window, never "always on top", so another
  app that covers Claude covers the tag too,
- it is never owned by the Claude window: an owner in another process would tie the two input
  queues together, and a hung Claude would freeze the studio.

Finding the windows reads the process list, so it runs on a worker thread every few seconds;
following them (position, minimised, z-order) is a few cheap Win32 calls on a short timer.
The name is the "window_name_tags" preference; the "move" button next to it (one click: the
session goes on in another account) is "window_move_button".
"""
from __future__ import annotations

import ctypes
import os
import threading
from ctypes import wintypes

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

import i18n
import svg_icons
from i18n import tr

PREF = "window_name_tags"
MOVE_PREF = "window_move_button"   # the "move" button that sends the session to another account
SCAN_MS = 4000          # look for opened / closed account windows
FOLLOW_MS = 60          # follow the windows that have a tag
TOP_GAP = 5             # logical px from the top of the window to the tag

_SWP_NOSIZE, _SWP_NOZORDER, _SWP_NOACTIVATE, _SWP_NOOWNERZORDER = 0x0001, 0x0004, 0x0010, 0x0200
_GW_HWNDPREV = 3
_GWL_STYLE, _GWL_EXSTYLE = -16, -20
_WS_CAPTION = 0x00C00000
_WS_EX_TOPMOST, _WS_EX_TOOLWINDOW, _WS_EX_TRANSPARENT = 0x00000008, 0x00000080, 0x00000020
_HWND_TOPMOST, _HWND_NOTOPMOST = -1, -2
_SW_SHOWNOACTIVATE = 4
_SWP_NOMOVE = 0x0002
_DWMWA_EXTENDED_FRAME_BOUNDS, _DWMWA_CLOAKED = 9, 14

_API = None


def _api():
    """user32 / dwmapi with prototypes, set once (64-bit handles stay whole)."""
    global _API
    if _API is None:
        user32 = ctypes.WinDLL("user32")
        dwm = ctypes.WinDLL("dwmapi")
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetWindow.restype = wintypes.HWND
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, wintypes.UINT]
        dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        _API = (user32, dwm)
    return _API


def _frame(hwnd: int) -> tuple[int, int, int, int] | None:
    """The window's visible bounds in physical pixels (without the invisible resize border)."""
    user32, dwm = _api()
    rect = wintypes.RECT()
    if dwm.DwmGetWindowAttribute(hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)) != 0:
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
    return rect.left, rect.top, rect.right, rect.bottom


def _app_window(hwnd: int) -> bool:
    """Claude's own window, with a title bar; not the invisible full-screen overlay it also opens
    (no caption, clicks pass through it), which would put a tag at the top of the screen."""
    user32, _ = _api()
    style = user32.GetWindowLongPtrW(hwnd, _GWL_STYLE)
    ex = user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE)
    return bool(style & _WS_CAPTION == _WS_CAPTION) and not ex & (_WS_EX_TOOLWINDOW | _WS_EX_TRANSPARENT)


def _topmost(hwnd) -> bool:
    user32, _ = _api()
    return bool(hwnd) and bool(user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOPMOST)


def _shown(hwnd: int) -> bool:
    """On screen: alive, visible, not minimised, not on another virtual desktop."""
    user32, dwm = _api()
    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    cloaked = wintypes.DWORD()
    dwm.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return not cloaked.value


class NameTag(QWidget):
    """The pill on a Claude window: a coloured dot, the account's name (when name tags are on)
    and a "move" button (when the move button is on). Never takes focus; with no button, clicks
    go through it to Claude."""

    HEIGHT = 22
    clicked = Signal(object)                 # QPoint: where to open the move menu (global)

    def __init__(self, name: str, color: str, *, show_name: bool = True, movable: bool = False):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        if not movable:
            flags |= Qt.WindowType.WindowTransparentForInput
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not movable)
        self.show_name, self.movable = bool(show_name), bool(movable)
        self._rtl = i18n.qt_direction() == Qt.LayoutDirection.RightToLeft
        self._font = QFont(self.font())
        self._font.setPixelSize(11)
        self._font.setBold(True)
        self._word = tr('نقل')
        self._hover = False
        self._name = None
        self._color = QColor(color)
        if movable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(tr('انقل هذه الجلسة إلى حساب آخر'))
        self.set_label(name, color)

    def set_label(self, name: str, color: str) -> None:
        name = " ".join(str(name).split())
        name = name if len(name) <= 28 else name[:27].rstrip() + "…"
        if name == self._name and QColor(color) == self._color:
            return
        self._name, self._color = name, QColor(color)
        self.setFixedSize(round(self._parts()[-1][1]), self.HEIGHT)
        self.update()

    def _parts(self) -> list[tuple[str, float, float]]:
        """(part, x, width) from the leading edge; the last item is ("end", total width, 0)."""
        fm = QFontMetrics(self._font)
        parts, x = [("dot", 10.0, 7.0)], 22.0
        if self.show_name and self._name:
            w = float(fm.horizontalAdvance(self._name))
            parts.append(("name", x, w))
            x += w + 8
        if self.movable:
            if len(parts) > 1:
                parts.append(("bar", x, 1.0))
                x += 8
            parts.append(("icon", x, 12.0))
            x += 16
            w = float(fm.horizontalAdvance(self._word))
            parts.append(("word", x, w))
            x += w + 2
        parts.append(("end", x + 8, 0.0))
        return parts

    def _box(self, x: float, w: float) -> float:
        return self.width() - x - w if self._rtl else x       # mirrored in a right-to-left UI

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.movable and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.mapToGlobal(QPoint(0 if not self._rtl else self.width(), self.height() + 4)))
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt naming
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        edge = QColor(self._color)
        edge.setAlpha(235 if self._hover else 170)
        p.setPen(QPen(edge, 1))
        p.setBrush(QColor(44, 36, 34, 240) if self._hover else QColor(22, 18, 18, 225))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        cy = r.center().y()
        p.setFont(self._font)
        for part, x, w in self._parts():
            left = self._box(x, w)
            if part == "dot":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self._color)
                p.drawEllipse(QRectF(left, cy - 3.5, 7, 7))
            elif part == "name":
                p.setPen(QColor("#F6EEDF"))
                p.drawText(QRectF(left, 0, w + 1, r.height()), Qt.AlignmentFlag.AlignVCenter, self._name)
            elif part == "bar":
                p.setPen(QPen(QColor(246, 238, 223, 60), 1))
                p.drawLine(QPointF(left, cy - 6), QPointF(left, cy + 6))
            elif part == "icon":
                p.drawPixmap(QRectF(left, cy - 6, 12, 12).toRect(),
                             svg_icons.svg_pixmap("relay", "#F2C987" if self._hover else "#E3C99E", 12))
            elif part == "word":
                p.setPen(QColor("#F2C987") if self._hover else QColor("#E3C99E"))
                p.drawText(QRectF(left, 0, w + 1, r.height()), Qt.AlignmentFlag.AlignVCenter, self._word)
        p.end()


class WindowBadges(QObject):
    """Keeps one NameTag on each open account window. `labels()` returns {window key: (name,
    colour)}, with studio_core.MAIN_KEY for the main account (find_profile_windows' keys).
    `on_move(window key, global point)` runs when a tag's "move" button is clicked."""

    _found = Signal(object)

    def __init__(self, parent: QObject, labels, find_windows, on_move=None):
        super().__init__(parent)
        self._labels = labels
        self._find_windows = find_windows
        self._on_move = on_move
        self.names, self.move = True, False         # what the tags show (configure)
        self._tags: dict[int, NameTag] = {}           # Claude window -> its tag
        self._keys: dict[int, str] = {}               # Claude window -> its account's window key
        self._where: dict[int, tuple] = {}            # last position given, to move only on change
        self._scanning = False
        self._found.connect(self._apply)
        self._scan = QTimer(self)
        self._scan.setInterval(SCAN_MS)
        self._scan.timeout.connect(self.rescan)
        self._follow = QTimer(self)
        self._follow.setInterval(FOLLOW_MS)
        self._follow.timeout.connect(self._track)

    def start(self) -> None:
        if os.name != "nt" or not (self.names or self.move):
            return
        self._scan.start()
        self.rescan()

    def stop(self) -> None:
        self._scan.stop()
        self._follow.stop()
        for hwnd in list(self._tags):
            self._drop(hwnd)

    def configure(self, *, names: bool, move: bool) -> None:
        """Show the name, the move button, both or nothing (then the tags go away)."""
        names, move = bool(names), bool(move)
        if (names, move) != (self.names, self.move):
            self.stop()                               # a tag takes clicks or not from its creation
        self.names, self.move = names, move
        if names or move:
            self.start()
        else:
            self.stop()

    def set_enabled(self, on: bool) -> None:
        self.configure(names=bool(on), move=self.move)

    def rescan(self) -> None:
        if self._scanning:
            return
        self._scanning = True

        def work() -> None:
            try:
                found = self._find_windows()
            except Exception:  # noqa: BLE001 - a missed scan only waits for the next one
                found = None
            self._found.emit(found)

        threading.Thread(target=work, name="window-badges", daemon=True).start()

    def _apply(self, found) -> None:
        self._scanning = False
        if found is None or not self._scan.isActive():
            return
        labels = self._labels() or {}
        wanted: dict[int, tuple[str, str]] = {}
        for key, hwnds in found.items():
            if key in labels:
                for hwnd in hwnds:
                    if _app_window(int(hwnd)):
                        wanted[int(hwnd)] = labels[key]
                        self._keys[int(hwnd)] = key
        for hwnd in [h for h in self._tags if h not in wanted]:
            self._drop(hwnd)
        for hwnd, (name, color) in wanted.items():
            tag = self._tags.get(hwnd)
            if tag is None:
                tag = NameTag(name, color, show_name=self.names, movable=self.move)
                tag.clicked.connect(lambda pos, h=hwnd: self._clicked(h, pos))
                self._tags[hwnd] = tag
            else:
                tag.set_label(name, color)
                self._where.pop(hwnd, None)            # its width may have changed
        if self._tags and not self._follow.isActive():
            self._follow.start()
        elif not self._tags:
            self._follow.stop()
        self._track()

    def _clicked(self, hwnd: int, pos) -> None:
        key = self._keys.get(hwnd)
        if key and self._on_move is not None:
            self._on_move(key, pos)

    def _drop(self, hwnd: int) -> None:
        tag = self._tags.pop(hwnd, None)
        self._where.pop(hwnd, None)
        self._keys.pop(hwnd, None)
        if tag is not None:
            tag.close()
            tag.deleteLater()

    def _track(self) -> None:
        user32, _ = _api()
        for hwnd, tag in list(self._tags.items()):
            if not user32.IsWindow(hwnd):
                self._drop(hwnd)
                continue
            if not _shown(hwnd):
                if tag.isVisible():
                    tag.hide()
                    self._where.pop(hwnd, None)
                continue
            frame = _frame(hwnd)
            if frame is None:
                continue
            if not tag.isVisible():
                tag.show()
            own = int(tag.winId())
            if user32.IsIconic(own):                 # "show desktop" minimises it too: it still
                user32.ShowWindow(own, _SW_SHOWNOACTIVATE)   # paints there but takes no clicks
                self._where.pop(hwnd, None)
            box = _frame(own) or (0, 0, tag.width(), tag.height())
            scale = max(1.0, tag.devicePixelRatioF())
            x = frame[0] + (frame[2] - frame[0] - (box[2] - box[0])) // 2
            y = frame[1] + round(TOP_GAP * scale)
            on_top = _topmost(hwnd)                  # a Claude window pinned "always on top"
            if _topmost(own) != on_top:              # the tag lives in the same band as its window
                user32.SetWindowPos(own, _HWND_TOPMOST if on_top else _HWND_NOTOPMOST, 0, 0, 0, 0,
                                    _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE)
            above = user32.GetWindow(hwnd, _GW_HWNDPREV)
            in_place = bool(above) and int(above) == own
            if in_place and self._where.get(hwnd) == (x, y):
                continue
            if above and _topmost(above) != on_top:
                above = None                         # the top of its band (HWND_TOP)
            # just above its Claude window (behind whatever is above that one)
            flags = _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_NOOWNERZORDER | (_SWP_NOZORDER if in_place else 0)
            user32.SetWindowPos(own, None if in_place or not above else above, x, y, 0, 0, flags)
            self._where[hwnd] = (x, y)
