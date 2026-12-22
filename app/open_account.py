# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Open one account and leave: what an account's Start menu shortcut and taskbar pin run.

    CladxSwitcher.exe --open-account "<name>"          (from source: pythonw studio.pyw …)

It does what a click on the account's card does (studio_core.focus_or_launch_account: its window comes
forward or its Claude starts, the other windows are minimized when that is on, nothing opens while
Claude is being updated) without the studio itself: no window, no tray icon, no message to a running
one. When the account cannot be opened, a message box says why.

It leaves the new window's taskbar icon to the studio, which looks for new windows by itself: an icon
belongs to the process that loaded it, so one set from here would go blank as this process ends.
"""
from __future__ import annotations


def _say(message: str) -> None:
    import ctypes

    import i18n
    import studio_core

    error_icon, foreground, right_to_left = 0x10, 0x10000, 0x80000 | 0x100000
    ctypes.windll.user32.MessageBoxW(None, message, studio_core.APP_NAME,
                                     error_icon | foreground | (right_to_left if i18n.is_rtl() else 0))


def _account(name: str) -> str | None:
    """The account's own folder name (Windows finds it in any case, the window list does not)."""
    import engine
    import studio_core

    if name == studio_core.MAIN_KEY:
        return name
    folders = [p.name for p in engine.list_profiles(engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname)]
    return next((f for f in folders if f.casefold() == name.casefold()), None)


def main(name: str) -> int:
    import engine
    import studio_core
    from i18n import tr

    studio_core.sanitize_inherited_env()       # as the studio does, before anything starts Claude
    try:
        engine.initialize_runtime()
        key = _account(name)
        if key is None:                        # deleted or renamed since: its pin stays on the taskbar
            _say(f"{name}\n\n{tr('الحساب غير موجود.')}")
            return 1
        studio_core.focus_or_launch_account(key, stamp=False)
    except Exception as exc:  # noqa: BLE001 - there is no window or console to show it in
        _say(str(exc))
        return 1
    return 0
