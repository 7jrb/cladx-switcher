# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""System-wide shortcuts (work from any app, even while the studio sits in the tray).

    Ctrl+Alt+1 … 9   open / bring up account 1 … 9 (the order shown in the studio)
    Ctrl+Alt+0       the recommended account
    Ctrl+Alt+F       show / hide the floating bar
    Ctrl+Alt+R       move the session you were just working on to the best other account

The modifier pair is a setting (Ctrl+Alt, Ctrl+Shift, Alt+Shift or Win+Alt).

Windows delivers them as WM_HOTKEY to the studio's own window; a native event filter turns them
into a callback. A combination another app already owns is skipped and reported, never forced.
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QAbstractNativeEventFilter

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x0008, 0x4000
_BASE_ID = 0xC1A0

BEST = "best"
FLOATING = "floating"
RELAY_NOW = "relay_now"

# modifier setting -> (Windows flags, label)
MODIFIERS: dict[str, tuple[int, str]] = {
    "ctrl_alt": (MOD_CONTROL | MOD_ALT, "Ctrl+Alt"),
    "ctrl_shift": (MOD_CONTROL | MOD_SHIFT, "Ctrl+Shift"),
    "alt_shift": (MOD_ALT | MOD_SHIFT, "Alt+Shift"),
    "win_alt": (MOD_WIN | MOD_ALT, "Win+Alt"),
}
DEFAULT_MODIFIER = "ctrl_alt"

# (action, virtual key, key name). Actions are an account index (0-based) or BEST / FLOATING / RELAY_NOW.
KEYS: tuple[tuple[object, int, str], ...] = (
    *((i, 0x31 + i, str(i + 1)) for i in range(9)),
    (BEST, 0x30, "0"),
    (FLOATING, 0x46, "F"),
    (RELAY_NOW, 0x52, "R"),
)


def bindings(modifier: str = DEFAULT_MODIFIER) -> tuple[tuple[object, int, str], ...]:
    """(action, virtual key, full label) for a modifier setting, e.g. (BEST, 0x30, "Ctrl+Alt+0")."""
    prefix = MODIFIERS.get(modifier, MODIFIERS[DEFAULT_MODIFIER])[1]
    return tuple((action, vk, f"{prefix}+{name}") for action, vk, name in KEYS)


BINDINGS = bindings()


def _types_a_character(vk: int) -> bool:
    """True when Ctrl+Alt+vk is AltGr+vk on any installed keyboard layout (e.g. "{" on German).

    Ctrl+Alt is how Windows reports AltGr, so claiming such a combination would stop the user
    typing that character anywhere.
    """
    if sys.platform != "win32":
        return False
    import ctypes

    user32 = ctypes.windll.user32
    count = user32.GetKeyboardLayoutList(0, None)
    layouts = (ctypes.c_void_p * max(1, count))()
    count = user32.GetKeyboardLayoutList(count, layouts)
    state = (ctypes.c_ubyte * 256)()
    state[0x11] = state[0x12] = 0x80              # VK_CONTROL, VK_MENU held
    buf = ctypes.create_unicode_buffer(8)
    for hkl in layouts[:count]:
        scan = user32.MapVirtualKeyExW(vk, 0, ctypes.c_void_p(hkl))
        # flag 4: do not change the keyboard's dead-key state while asking
        n = user32.ToUnicodeEx(vk, scan, state, buf, 8, 4, ctypes.c_void_p(hkl))
        if n > 0 and buf.value and buf.value[0].isprintable() and not buf.value[0].isspace():
            return True
    return False


class GlobalHotkeys(QAbstractNativeEventFilter):
    def __init__(self, hwnd: int, on_action, modifier: str = DEFAULT_MODIFIER):
        super().__init__()
        self.modifier = modifier if modifier in MODIFIERS else DEFAULT_MODIFIER
        self._hwnd = int(hwnd)
        self._on_action = on_action
        self._ids: dict[int, object] = {}
        self.failed: list[str] = []

    @property
    def active(self) -> bool:
        return bool(self._ids)

    def register(self) -> list[str]:
        """Register every binding; returns the labels another app already owns."""
        self.unregister()
        if sys.platform != "win32":
            return []
        import ctypes

        user32 = ctypes.windll.user32
        self.failed = []
        flags = MODIFIERS[self.modifier][0]
        for n, (action, vk, label) in enumerate(bindings(self.modifier)):
            hk_id = _BASE_ID + n
            # Ctrl+Alt is AltGr: a key that types a character there stays free for typing
            if self.modifier == "ctrl_alt" and _types_a_character(vk):
                self.failed.append(label)
                continue
            if user32.RegisterHotKey(self._hwnd, hk_id, flags | MOD_NOREPEAT, vk):
                self._ids[hk_id] = action
            else:
                self.failed.append(label)
        return self.failed

    def unregister(self) -> None:
        if sys.platform == "win32" and self._ids:
            import ctypes

            for hk_id in self._ids:
                ctypes.windll.user32.UnregisterHotKey(self._hwnd, hk_id)
        self._ids.clear()

    def nativeEventFilter(self, event_type, message):
        if self._ids and bytes(event_type) == b"windows_generic_MSG":
            from ctypes import wintypes

            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and int(msg.wParam) in self._ids:
                self._on_action(self._ids[int(msg.wParam)])
                return True, 0
        return False, 0
