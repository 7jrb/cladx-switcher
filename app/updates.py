# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Start with Windows, and a once-a-day look at the project's latest GitHub release.

The update check sends one anonymous request to api.github.com (no account data, no token) and
only tells the user; it never downloads or installs anything by itself. Updating is a click on
Update (self_update.py).
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request

STUDIO_VERSION = "1.0.12"
# Public "owner/repo" whose releases carry the Setup (the source repository is private); empty turns the check off.
UPDATE_REPO = "7jrb/cladx-switcher"
_CHECK_EVERY = 24 * 3600

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "CladxSwitcher"


# --- start with Windows --- #
def _launch_command() -> str:
    import studio_core

    return studio_core.studio_command_line("--tray")


def autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, _RUN_VALUE)
            return bool(value)
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    """Start quietly in the tray at sign-in (current user only, no admin rights)."""
    if sys.platform != "win32":
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(key, _RUN_VALUE)
            except OSError:
                pass


# --- updates --- #
def _parse(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3]) or (0,)


def is_newer(latest: str, current: str = STUDIO_VERSION) -> bool:
    return _parse(latest) > _parse(current)


def latest_release_data(repo: str | None = None, timeout: float = 8.0) -> dict | None:
    """GitHub's answer for the newest release (tag, page, files), or None."""
    repo = UPDATE_REPO if repo is None else repo
    if not repo:
        return None
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "CladxSwitcher-update-check"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def latest_release(repo: str | None = None, timeout: float = 8.0) -> tuple[str, str] | None:
    """(tag, page url) of the newest release, or None."""
    repo = UPDATE_REPO if repo is None else repo
    data = latest_release_data(repo, timeout)
    if not data:
        return None
    tag = str(data.get("tag_name") or "")
    url = str(data.get("html_url") or f"https://github.com/{repo}/releases/latest")
    return (tag, url) if tag else None


def check_due(last_check: float, now: float | None = None) -> bool:
    return bool(UPDATE_REPO) and ((time.time() if now is None else now) - float(last_check or 0)) >= _CHECK_EVERY
