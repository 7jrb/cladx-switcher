# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Claude Desktop's own Windows notification, turned off while the studio sends its own.

Claude Desktop says only "Claude": with several accounts open you cannot tell which one just
finished, and the studio's own notice (`session_done`) says the account's name, shows its icon
and opens that very session when you click it. Both at once means two toasts for one event, so
while the studio's notice is on, Claude Desktop's is turned off.

It is the same switch Windows itself offers under Settings → Notifications → Claude: the
`Enabled` value under the app's key in

    HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Notifications\\Settings\\<AppUserModelID>

Nothing else is touched: Claude Desktop is not modified, and no other app's key is read or
written. What was there before is remembered in the studio's own prefs, so turning the switch
off again (or quitting the studio) puts Windows back exactly as it was.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import engine

PREF = "mute_claude_notices"          # the switch; applied only while "session_done_notice" is on
_SAVED_PREF = "claude_notices_saved"  # {AppUserModelID: the Enabled value before we touched it}

SETTINGS_KEY = r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
_VALUE = "Enabled"
_AUMID_RE = re.compile(r"^[A-Za-z0-9._!-]{1,256}$")


def _winreg():
    if os.name != "nt":
        return None
    import winreg

    return winreg


def _manifest_app_id(package_dir: Path, exe_name: str) -> str:
    """The <Application Id> of the package's own window app, from its AppxManifest."""
    import xml.etree.ElementTree as ET

    try:
        root = ET.parse(package_dir / "AppxManifest.xml").getroot()
    except (OSError, ET.ParseError):
        return ""
    wanted = exe_name.casefold()
    first = ""
    for node in root.iter():
        if not node.tag.endswith("}Application") and node.tag != "Application":
            continue
        app_id = (node.get("Id") or "").strip()
        exe = (node.get("Executable") or "").replace("/", "\\").casefold()
        if not app_id:
            continue
        first = first or app_id
        if exe.rsplit("\\", 1)[-1] == wanted:
            return app_id
    return first


def _installed_aumid(app=None) -> str:
    """The app's AppUserModelID from the package it is installed as: "<family>!<app id>"."""
    app = app or engine.CLAUDE
    try:
        exe = engine.find_app_exe(app=app)
    except Exception:  # noqa: BLE001 - the registry scan below still finds a key that exists
        exe = None
    if exe is None:
        return ""
    package = next((p for p in exe.parents if p.name.casefold().startswith(app.package_prefix.casefold())
                    and f"__{app.publisher_hash}".casefold() in p.name.casefold()), None)
    if package is None:
        return ""
    app_id = _manifest_app_id(package, app.exe_name)
    family = f"{app.package_prefix}{app.publisher_hash}"      # e.g. Claude_pzs8sxrjxfjjc
    return f"{family}!{app_id}" if app_id else ""


def _known_aumids(app=None) -> list[str]:
    """Keys Windows already has for this app: its package one, and the older Electron shapes."""
    app = app or engine.CLAUDE
    winreg = _winreg()
    if winreg is None:
        return []
    family = f"{app.package_prefix}{app.publisher_hash}".casefold()
    squirrel = f"com.squirrel.{app.display}.".casefold()
    found: list[str] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SETTINGS_KEY) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    name = winreg.EnumKey(root, i)
                except OSError:
                    break
                low = name.casefold()
                if low == app.display.casefold() or low.startswith(squirrel) \
                        or (low.startswith(f"{family}!") and _AUMID_RE.match(name)):
                    found.append(name)
    except OSError:
        return []
    return found


def app_aumids(app=None) -> list[str]:
    """Every notification key that belongs to this app on this PC (usually one)."""
    out = _known_aumids(app)
    one = _installed_aumid(app)
    if one and one not in out:
        out.append(one)
    return [a for a in out if _AUMID_RE.match(a)]


def _read(aumid: str):
    """The app's `Enabled` value, or None when Windows has none (the default: notifications on)."""
    winreg = _winreg()
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{SETTINGS_KEY}\\{aumid}") as key:
            value, kind = winreg.QueryValueEx(key, _VALUE)
    except OSError:
        return None
    return int(value) if kind == winreg.REG_DWORD else None


def _write(aumid: str, value: int | None) -> bool:
    """Set `Enabled` (0 off, 1 on), or remove it so Windows falls back to its default."""
    winreg = _winreg()
    if winreg is None:
        return False
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, f"{SETTINGS_KEY}\\{aumid}", 0,
                                winreg.KEY_SET_VALUE) as key:
            if value is None:
                try:
                    winreg.DeleteValue(key, _VALUE)
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(key, _VALUE, 0, winreg.REG_DWORD, int(value))
    except OSError:
        return False
    return True


def _saved() -> dict:
    import studio_core

    saved = studio_core.get_studio_pref(_SAVED_PREF, None)
    return dict(saved) if isinstance(saved, dict) else {}


def _remember(saved: dict) -> None:
    import studio_core

    studio_core.set_studio_pref(_SAVED_PREF, saved)


def muted(app=None) -> bool:
    """True when every key this app has is turned off right now."""
    keys = app_aumids(app)
    return bool(keys) and all(_read(a) == 0 for a in keys)


def mute(app=None) -> int:
    """Turn the app's Windows notifications off, remembering what was there. Returns how many keys."""
    saved = _saved()
    done = 0
    for aumid in app_aumids(app):
        was = _read(aumid)
        if was == 0 and aumid in saved:
            done += 1
            continue                            # already ours
        if not _write(aumid, 0):
            continue
        if aumid not in saved:
            saved[aumid] = was                  # None = Windows had no value of its own
        done += 1
    if done:
        _remember(saved)
    return done


def restore(_app=None) -> int:
    """Put back what Windows had before `mute()`, and forget it.

    Only the keys this module turned off are written: anything we never touched (another app, or
    a switch the user set themselves after ours) is left exactly as it is."""
    saved = _saved()
    if not saved:
        return 0
    done = 0
    for aumid in sorted(saved):
        if not _AUMID_RE.match(str(aumid)):
            saved.pop(aumid, None)              # not a key we could have written
            continue
        was = saved[aumid]
        if _write(aumid, None if was is None else int(was)):
            saved.pop(aumid, None)
            done += 1
    _remember(saved)
    return done


def apply(on: bool, app=None) -> int:
    """`on`: the studio sends the notice, so Claude Desktop's is turned off; else Windows goes back."""
    return mute(app) if on else restore(app)


def wanted() -> bool:
    """What the settings ask for: the studio's own notice is on and so is this switch."""
    import studio_core
    import studio_dialogs

    return bool(studio_dialogs.session_done_enabled() and studio_core.get_studio_pref(PREF, True))


def sync() -> int:
    """Make Windows match the settings. Safe to call at start-up, on a toggle and on quit."""
    if os.name != "nt":
        return 0
    try:
        return apply(wanted())
    except Exception:  # noqa: BLE001 - a notification switch is never worth an error dialog
        return 0
