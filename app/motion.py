# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Whether the interface animates: the app's own switch (Settings) and Windows' "Animation effects".

Windows users who turn animations off (Settings > Accessibility > Visual effects) get instant
changes here too; the app's switch can turn motion off on top of that, never on against it.
"""
from __future__ import annotations

import sys

import studio_core

PREF = "animations"
_SPI_GETCLIENTAREAANIMATION = 0x1042


def windows_allows_motion() -> bool:
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        value = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(_SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(value), 0)
        return bool(value.value) if ok else True
    except (AttributeError, OSError):
        return True


def app_allows_motion() -> bool:
    return bool(studio_core.get_studio_pref(PREF, True))


def enabled() -> bool:
    return app_allows_motion() and windows_allows_motion()
