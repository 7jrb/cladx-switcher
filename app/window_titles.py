# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The account's name as the title of its Claude Desktop window, so the taskbar says which is which.

Claude Desktop titles every window "Claude". That title is what Windows shows in the taskbar's
tooltip and thumbnails, in Alt+Tab and in the window switcher, so with several accounts open all
of them read "Claude" and only the icon tells them apart. Here each window is titled with its own
account's name instead — the name you gave it in the studio.

Nothing of Claude's is changed: setting a window's title is one message to it (WM_SETTEXT, what
SetWindowText sends), and the title Claude gave it is remembered and put back when the switch goes
off, when the studio quits and on uninstall. Claude re-titles its window now and then (a new
window, an update), so the names are re-applied every couple of seconds; reading a title uses
`InternalGetWindowText`, which answers from the window's own data without a message to Claude, each
pass runs on a worker thread, and every write gives up after a timeout, so a Claude that stopped
answering never stalls the studio.
"""
from __future__ import annotations

import ctypes
import os
import threading
from ctypes import wintypes

from PySide6.QtCore import QObject, QTimer, Signal

import engine
import window_badges

PREF = "window_title_names"
SCAN_MS = 2000            # Claude re-titles its window on its own now and then
MAX_TITLE = 64
WRITE_MS = 1500           # longest wait for a title to be taken; a hung Claude is given up on
QUIT_MS = 400             # shorter on the way out: the studio never waits to close

_WM_SETTEXT = 0x000C
_SMTO_ABORTIFHUNG = 0x0002

_API = None


def _api():
    global _API
    if _API is None:
        user32 = ctypes.WinDLL("user32")
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                               ctypes.c_void_p, wintypes.UINT, wintypes.UINT,
                                               ctypes.POINTER(ctypes.c_size_t)]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        read = user32.GetWindowTextW
        if hasattr(user32, "InternalGetWindowText"):     # no message to the owning app
            user32.InternalGetWindowText.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.InternalGetWindowText.restype = ctypes.c_int
            read = user32.InternalGetWindowText
        _API = (user32, read)
    return _API


def title_of(hwnd: int) -> str:
    """The window's title, read from the window's own data (no message to the app that owns it)."""
    if os.name != "nt" or not hwnd:
        return ""
    user32, read = _api()
    if not user32.IsWindow(hwnd):
        return ""
    buf = ctypes.create_unicode_buffer(512)
    try:
        read(hwnd, buf, len(buf))
    except (OSError, ctypes.ArgumentError):
        return ""
    return buf.value


def set_title(hwnd: int, text: str, *, timeout_ms: int = WRITE_MS) -> bool:
    """Give the window this title, unless it has it already.

    This is what SetWindowText does for a window of another process — WM_SETTEXT, which Windows
    marshals across — but with a timeout, so a Claude that stopped answering messages costs a wait
    of at most `timeout_ms` instead of hanging the thread for good."""
    if os.name != "nt" or not hwnd or not text:
        return False
    user32, _ = _api()
    if not user32.IsWindow(hwnd):
        return False
    if title_of(hwnd) == text:
        return True
    buf = ctypes.create_unicode_buffer(text)
    answer = ctypes.c_size_t()
    try:
        sent = user32.SendMessageTimeoutW(hwnd, _WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p),
                                          _SMTO_ABORTIFHUNG, int(timeout_ms), ctypes.byref(answer))
    except (OSError, ctypes.ArgumentError):
        return False
    return bool(sent)


def shorten(name: str) -> str:
    """The name as a window title: on one line, cut to fit, and with any e-mail address cut to
    "name@…" — a window title is readable by every app on the PC, and shows in screenshots and
    while sharing a screen, so the full address of an account never goes in it."""
    import studio_core

    name = studio_core.hide_emails(" ".join(str(name).split()))
    return name if len(name) <= MAX_TITLE else name[:MAX_TITLE - 1].rstrip() + "…"


def rename(windows: dict, names: dict[str, str], known: dict[int, str], *,
           default_title: str = "", is_app_window=None) -> tuple[dict[int, str], set]:
    """Title each account window with its account's name.

    `windows`: {window key: [hwnd]} from studio_core.find_profile_windows. `names`: {window key:
    account name}. `known`: the windows already renamed, and the title Claude had given each.
    Returns (the title Claude had given each window renamed here, every window that has its name).
    Runs off the UI thread: it only reads and writes window titles.

    A window that already wears its account's name and is in no record was renamed by a run that
    never got to put the title back (the studio was killed, or the PC went off). Its own title is
    taken to be Claude Desktop's, so the switch can still undo it."""
    before: dict[int, str] = {}
    titled: set = set()
    for key, hwnds in (windows or {}).items():
        name = shorten(names.get(key) or "")
        if not name:
            continue
        for raw in hwnds or []:
            hwnd = int(raw)
            if not (is_app_window or window_badges.app_window)(hwnd):
                continue
            was = title_of(hwnd)
            if not was:
                continue                         # gone, or no title of its own
            if was == name:
                titled.add(hwnd)
                if hwnd not in known and hwnd not in before:
                    before[hwnd] = default_title or engine.CLAUDE.display   # renamed by a run cut short
                continue
            if hwnd not in known and hwnd not in before:
                before[hwnd] = was               # what Claude called it, to put back later
            if set_title(hwnd, name):
                titled.add(hwnd)
    return before, titled


class WindowTitles(QObject):
    """Keeps every open account window titled with its account's name.

    `labels()` returns {window key: (name, colour)} — the same map the name tags use, so a renamed
    account shows its new name on the next pass. `find_windows()` is
    studio_core.find_profile_windows."""

    _done = Signal(object)

    def __init__(self, parent: QObject, labels, find_windows, *, default_title: str = "", is_app_window=None):
        super().__init__(parent)
        self._labels = labels
        self._find_windows = find_windows
        self._default = default_title            # the app's own title ("Claude", "ChatGPT")
        self._is_app_window = is_app_window      # its real window (ChatGPT draws its own title bar)
        self._was: dict[int, str] = {}           # window -> the title Claude had given it
        self._busy = False
        self._done.connect(self._record)
        self._scan = QTimer(self)
        self._scan.setInterval(SCAN_MS)
        self._scan.timeout.connect(self.rescan)

    def start(self) -> None:
        if os.name != "nt":
            return
        self._scan.start()
        self.rescan()

    def stop(self, *, restore: bool = True, wait: bool = False) -> None:
        """Stop, and put back the title Claude had given each window it renamed.

        `wait`: the studio is closing, so the titles go back before it goes (each write gives up
        after QUIT_MS) instead of on a thread that the exit would cut short."""
        self._scan.stop()
        was, self._was = dict(self._was), {}
        if not restore or not was:
            return
        if wait:
            for hwnd, text in was.items():
                set_title(hwnd, text, timeout_ms=QUIT_MS)
        else:
            self._put_back(was)

    def set_enabled(self, on: bool) -> None:
        if on:
            self.start()
        else:
            self.stop()

    def rescan(self) -> None:
        if self._busy or not self._scan.isActive():
            return
        names = {key: name for key, (name, _c) in (self._labels() or {}).items() if name}
        if not names:
            return
        self._busy = True
        known = dict(self._was)

        def work() -> None:
            result = None
            try:
                result = rename(self._find_windows(), names, known, default_title=self._default,
                                is_app_window=self._is_app_window)
            except Exception:  # noqa: BLE001 - a missed pass only waits for the next one
                pass
            self._done.emit(result)

        threading.Thread(target=work, name="window-titles", daemon=True).start()

    def _record(self, result) -> None:
        self._busy = False
        if result is None or not self._scan.isActive():
            return
        before, titled = result
        self._was.update(before)
        gone = {h: t for h, t in self._was.items() if h not in titled}
        for hwnd in gone:
            self._was.pop(hwnd, None)
        self._put_back(gone)                     # it closed, or its account is no longer listed

    def _put_back(self, titles: dict[int, str]) -> None:
        if not titles:
            return
        threading.Thread(target=lambda: [set_title(h, t) for h, t in titles.items()],
                         name="window-titles-restore", daemon=True).start()
