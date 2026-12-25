# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Hardened Studio backend over the engine & usage core.

Key guarantees:
1. Consumption parity: launches the official Microsoft Store / WindowsApps
   claude.exe directly with --user-data-dir (never SDK, never claude -p).
2. Zero-touch Main protection: never stashes, moves, renames, or deletes the
   user's primary Claude-Data profile directory.
3. Resilient usage readout: combines cookie-store sessionKey lookup with
   in-memory shared-read oauth:tokenCacheV2 fallback so running accounts
   report live email + 5h/7d quota without closing Claude.
4. Safe sign-in & session continuity: supports direct claude:// callback relay
   to an isolated profile and add-only Claude Code session index relay.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, NamedTuple

import claude_hold
import detached
import engine
import paths
import session_format
import shell_link
import taskbar_tagger
import usage
import winproc
from i18n import tr

MAIN_KEY = "__main__"
APP_BRAND = "Cladx"
APP_TAGLINE = "Switcher"
APP_NAME = f"{APP_BRAND} {APP_TAGLINE}"
STUDIO_META_FILE = engine.RUNTIME_DIR / "studio_meta.json"
_PROJECTS_ROOT = Path.home() / ".claude" / "projects"
_OAUTH_PROFILE_URL = "https://api.anthropic.com/api/oauth/profile"
_OAUTH_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
_OAUTH_LOCK = threading.Lock()

_USER32 = ctypes.windll.user32
_SW_MINIMIZE = 6
_SW_RESTORE = 9
_SW_SHOW = 5
_GW_OWNER = 4


@dataclass
class AccountSnapshot:
    key: str
    display_name: str
    is_main: bool
    profile_dir: Path | None
    userdata_dir: Path | None
    color_hex: str
    running: bool = False
    pids: list[int] = field(default_factory=list)
    window_count: int = 0
    window_handles: list[int] = field(default_factory=list)
    signed_in: bool = False
    account_label: str = ""
    rows: list[tuple[str, float, str]] = field(default_factory=list)
    status_note: str = ""
    usage_error: str = ""
    login_issue: str = ""               # "Session expired" / "Signed out": claude.ai wants a new sign-in; "" = fine
    login_renewed: bool = False         # signed in again since a refusal, and not read yet
    usage_fetched: bool = False
    login_expires: float = 0.0          # epoch s when a new sign-in is needed; 0 = unknown
    user_note: str = ""                 # the user's own label, e.g. "Personal", "Client X"
    plan: str = ""                      # subscription read from the account profile: "Pro", "Ultra", "Team"...
    sub_status: str = ""                # billing state: "active", "trialing", "past_due", "canceled"... "" = unknown
    sub_ends: float = 0.0               # epoch s of the next renewal, or of the end of paid access; 0 = unknown
    sub_renews: bool = False            # True: sub_ends is a renewal; False: the plan stops then
    sub_manual: bool = False            # sub_ends is the owner's own date (account menu), not claude.ai's
    sub_wait: str = ""                  # no date yet and why: "locked" (its Claude is open), "absent"...


@dataclass
class CodeSessionEntry:
    source_key: str
    source_name: str
    account_uuid: str
    org_uuid: str
    filename: str
    file_path: Path
    cli_session_id: str
    title: str
    cwd: str
    last_activity: str
    sort_ts: float = 0.0
    raw_tokens: int = 0
    raw_bytes: int = 0
    is_compact: bool = False
    focused_at: float = 0.0          # when Claude Desktop last showed it to its owner (ms), 0 = never


# --- Metadata -------------------------------------------------------------- #
# Variables a Claude Code / Claude Desktop session sets for ITS OWN account. A studio started
# from inside such a session (a terminal in a Code tab, an agent) would inherit them and pass
# them to every Claude window it launches: another account's email, UUIDs and session tokens,
# and that profile's redirected LOCALAPPDATA. Never forward them.
_SESSION_ENV_PREFIXES = ("CLAUDE_CODE_", "CLAUDE_AGENT_SDK_", "CLAUDE_PREVIEW_")
_SESSION_ENV_NAMES = {"CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT"}
_PROFILE_ENV_VARS = ("LOCALAPPDATA", "CODEX_HOME", "CODEX_ELECTRON_USER_DATA_PATH")


def sanitize_inherited_env(env: dict[str, str] | None = None) -> list[str]:
    """Drop another session's identity from `env` (default: os.environ). Returns what changed."""
    env = os.environ if env is None else env
    changed: list[str] = []
    for name in list(env):
        if name.upper() in _SESSION_ENV_NAMES or name.upper().startswith(_SESSION_ENV_PREFIXES):
            del env[name]
            changed.append(name)
    root = str(engine.PROJECT_DIR.resolve()).lower()
    for name in _PROFILE_ENV_VARS:
        value = env.get(name)
        if not value:
            continue
        try:
            inside = str(Path(value).resolve()).lower().startswith(root)
        except OSError:
            inside = False
        if not inside:
            continue
        if name == "LOCALAPPDATA":
            env[name] = str(Path(env.get("USERPROFILE") or Path.home()) / "AppData" / "Local")
        else:
            del env[name]
        changed.append(name)
    return changed


def load_studio_meta() -> dict:
    """The studio's settings to read. A change goes through _mutate_studio_meta, never load and save."""
    return engine.load_state_file(STUDIO_META_FILE)


def save_studio_meta(meta: dict) -> None:
    with engine.file_lock(STUDIO_META_FILE.with_suffix(".lock")):
        engine.save_state_file(STUDIO_META_FILE, json.dumps(meta, indent=2).encode("utf-8"))


def _mutate_studio_meta(mutator) -> dict:
    """Change the settings under their lock. Raises OSError, with nothing changed, when the file cannot
    be read now (engine.state_file_to_save): everything else in it would be lost."""
    with engine.file_lock(STUDIO_META_FILE.with_suffix(".lock")):
        meta = engine.state_file_to_save(STUDIO_META_FILE)
        mutator(meta)
        engine.save_state_file(STUDIO_META_FILE, json.dumps(meta, indent=2, ensure_ascii=False).encode("utf-8"))
        return meta


def _icon_cache_path(key: str) -> Path:
    return taskbar_tagger.profile_icon_path(key)


def _icon_versions(key: str) -> list[Path]:
    """Every .ico this account has had: the old fixed name and each look (profile_icon_path)."""
    base = _icon_cache_path(key)
    try:
        return [base] + sorted(base.parent.glob(f"{taskbar_tagger._safe_name(key)}.*.ico"))
    except OSError:
        return [base]


def _unlink_icon_cache(key: str, keep: Path | None = None) -> None:
    try:
        for old in _icon_versions(key):
            if old != keep:
                old.unlink(missing_ok=True)
        for old in _icon_cache_path(key).parent.glob(f"{taskbar_tagger._safe_name(key)}_badge_*.png"):
            old.unlink(missing_ok=True)
    except OSError:
        pass


def get_profile_badge(key: str) -> int:
    """The account's order number: Main is always 1, every other account keeps the number it
    was first given (the lowest free one), which picks its default theme."""
    if key == MAIN_KEY:
        return 1
    badges = load_studio_meta().get("badges", {})
    if isinstance(badges, dict) and isinstance(badges.get(key), int) and badges[key] >= 2:
        return badges[key]
    result = {}

    def _apply(meta: dict) -> None:
        node = meta.get("badges")
        if not isinstance(node, dict):
            node = {}
            meta["badges"] = node
        if isinstance(node.get(key), int) and node[key] >= 2:
            result["n"] = node[key]
            return
        n = _lowest_free_badge(node, key)
        node[key] = n
        result["n"] = n

    _mutate_studio_meta(_apply)
    return result["n"]


def _set_profile_badge(key: str, number: int) -> None:
    def _apply(meta: dict) -> None:
        node = meta.get("badges")
        if not isinstance(node, dict):
            node = {}
            meta["badges"] = node
        node[key] = number

    _mutate_studio_meta(_apply)


def _lowest_free_badge(node: dict, key: str) -> int:
    used = {v for k, v in node.items() if k != key and isinstance(v, int)}
    n = 2
    while n in used:
        n += 1
    return n


def theme_color_for_number(number: int) -> str:
    """The theme an account with no saved colour has had from its number (the 2nd account the
    first theme, and so on, over the first six), so it never changes by itself."""
    themes = taskbar_tagger.LEGACY_THEMES
    return themes[(max(2, number) - 2) % len(themes)][1]


def themes_in_use() -> dict[str, list[str]]:
    """{theme accent: [account keys]} for the added accounts on this PC."""
    used: dict[str, list[str]] = {}
    for prof in engine.list_profiles(engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname):
        key = str(getattr(prof, "name", prof))
        if key and key != MAIN_KEY:
            used.setdefault(get_profile_color(key), []).append(key)
    return used


def suggest_new_profile_color() -> str:
    """The theme for a new account: the first one no account has, so every account looks
    different; when all are taken, the one fewest accounts share."""
    used = themes_in_use()
    themes = taskbar_tagger.THEMES
    free = [hx for _, hx in themes if not used.get(hx)]
    if free:
        return free[0]
    return min(themes, key=lambda t: (len(used.get(t[1], [])), themes.index(t)))[1]


def get_profile_theme(key: str) -> str:
    """'claude' for Main (Claude's own icon), else one of taskbar_tagger.THEMES."""
    if key == MAIN_KEY:
        return "claude"
    return taskbar_tagger.theme_for_color(get_profile_color(key))


def _theme_art_mtime(theme: str) -> float:
    art = taskbar_tagger.theme_png(theme)
    try:
        return art.stat().st_mtime if art else 0.0
    except OSError:
        return 0.0


TASKBAR_BADGE_PREF = "taskbar_badges"


def profile_badge_text(key: str) -> str:
    """The letters on the account's taskbar icon (from its name, see taskbar_tagger.badge_text);
    "" when they are switched off."""
    if not get_studio_pref(TASKBAR_BADGE_PREF, False):
        return ""
    return taskbar_tagger.badge_text(effective_display_name(key, get_profile_alias(key)))


def ensure_profile_icon(key: str) -> Path:
    """The account's taskbar .ico (its own picture, else its themed Claude tile). Each look has
    its own file name (taskbar_tagger.profile_icon_path), built once; older looks are removed."""
    theme = get_profile_theme(key)
    own = profile_picture(key)
    try:
        art_mtime = own.stat().st_mtime if own else _theme_art_mtime(theme)
    except OSError:
        art_mtime = 0.0
    badge = profile_badge_text(key)
    look = hashlib.sha1(f"{theme}|{'own' if own else 'theme'}|{art_mtime:.3f}|{badge}".encode("utf-8")).hexdigest()[:8]
    icon = taskbar_tagger.profile_icon_path(key, look)
    if not icon.is_file():
        taskbar_tagger.generate_profile_icon(key, get_profile_color(key), icon, theme=theme, art=own, badge=badge)
        _unlink_icon_cache(key, keep=icon)
    return icon


# --- An account's own picture --------------------------------------------------- #
# A picture the user picked replaces the theme tile everywhere the account shows: its card, the
# menus and lists, and (for an added account) its taskbar button. It is kept in data/pictures;
# Main's own Claude files are never touched.
def profile_picture_path(key: str) -> Path:
    return engine.RUNTIME_DIR / "pictures" / f"{taskbar_tagger._safe_name(key)}.png"


def profile_picture(key: str) -> Path | None:
    path = profile_picture_path(key)
    return path if path.is_file() else None


def _picture_changed(key: str) -> None:
    _unlink_icon_cache(key)
    if key != MAIN_KEY:
        stamp_open_account_windows(key)


def set_profile_picture(key: str, source: Path) -> Path:
    """Use a picture of the user's own for this account. ValueError when it cannot be read."""
    try:
        path = taskbar_tagger.make_picture_tile(Path(source), profile_picture_path(key))
    except ValueError:
        raise ValueError(tr('تعذّر فتح هذه الصورة.')) from None
    except OSError:
        raise OSError(tr('تعذّر حفظ الصورة.')) from None
    _picture_changed(key)
    return path


def clear_profile_picture(key: str) -> bool:
    """Back to the theme tile. False when the account had no picture of its own."""
    path = profile_picture_path(key)
    if not path.is_file():
        return False
    path.unlink()
    _picture_changed(key)
    return True


def profile_icon_png(key: str, color_hex: str | None = None) -> Path | None:
    """The picture the account card shows: the user's own picture when there is one, else
    Claude's own icon for Main and the theme tile (the same art as its taskbar icon) for the
    others. `color_hex` (the snapshot's) saves a metadata read."""
    own = profile_picture(key)
    if own:
        return own
    if key == MAIN_KEY:
        return taskbar_tagger._find_claude_asset_png()
    theme = taskbar_tagger.theme_for_color(color_hex) if color_hex else get_profile_theme(key)
    return taskbar_tagger.theme_png(theme)


def get_profile_color(key: str) -> str:
    """The account's accent: always one of the theme colours (older colours snap to the
    nearest theme); an account without one takes the theme of its number."""
    if key == MAIN_KEY:
        return taskbar_tagger.CLAUDE_COLOR
    meta = load_studio_meta()
    colors = meta.get("colors", {})
    if isinstance(colors, dict) and isinstance(colors.get(key), str):
        return taskbar_tagger.theme_color(taskbar_tagger.theme_for_color(colors[key]))
    return theme_color_for_number(get_profile_badge(key))


def set_profile_color(key: str, color_hex: str) -> str:
    norm = taskbar_tagger.theme_color(taskbar_tagger.theme_for_color(color_hex))

    def _apply(meta: dict) -> None:
        colors = meta.get("colors")
        if not isinstance(colors, dict):
            colors = {}
            meta["colors"] = colors
        colors[key] = norm

    _mutate_studio_meta(_apply)
    _unlink_icon_cache(key)
    if key != MAIN_KEY:
        stamp_open_account_windows(key)
    return norm


def get_profile_alias(key: str) -> str:
    meta = load_studio_meta()
    aliases = meta.get("aliases", {})
    if isinstance(aliases, dict) and isinstance(aliases.get(key), str):
        return aliases[key].strip()
    return ""


def set_profile_alias(key: str, alias: str) -> str:
    clean = alias.strip()

    def _apply(meta: dict) -> None:
        aliases = meta.get("aliases")
        if not isinstance(aliases, dict):
            aliases = {}
            meta["aliases"] = aliases
        if clean:
            aliases[key] = clean
        else:
            aliases.pop(key, None)

    _mutate_studio_meta(_apply)
    if key != MAIN_KEY:
        stamp_open_account_windows(key)        # the letters on its taskbar icon follow the name
    return clean


def get_profile_note(key: str) -> str:
    notes = load_studio_meta().get("notes", {})
    value = notes.get(key) if isinstance(notes, dict) else None
    return value.strip() if isinstance(value, str) else ""


def set_profile_note(key: str, note: str) -> str:
    clean = " ".join(note.split())[:40]

    def _apply(meta: dict) -> None:
        notes = meta.get("notes")
        if not isinstance(notes, dict):
            notes = {}
            meta["notes"] = notes
        if clean:
            notes[key] = clean
        else:
            notes.pop(key, None)

    _mutate_studio_meta(_apply)
    return clean


def get_studio_pref(name: str, default=None):
    prefs = load_studio_meta().get("prefs", {})
    if isinstance(prefs, dict) and name in prefs:
        return prefs[name]
    return default


def set_studio_pref(name: str, value) -> None:
    def _apply(meta: dict) -> None:
        prefs = meta.get("prefs")
        if not isinstance(prefs, dict):
            prefs = {}
            meta["prefs"] = prefs
        prefs[name] = value

    _mutate_studio_meta(_apply)


def _cleanup_profile_meta(key: str) -> None:
    def _apply(meta: dict) -> None:
        for bucket in ("colors", "aliases", "badges", "notes", "plans"):
            node = meta.get(bucket)
            if isinstance(node, dict):
                node.pop(key, None)
        modes = meta.get("work_modes")
        if isinstance(modes, dict):
            for name, keys in list(modes.items()):
                if isinstance(keys, list) and key in keys:
                    modes[name] = [k for k in keys if k != key]
        bound = meta.get("project_accounts")
        if isinstance(bound, dict):
            for path in [p for p, k in bound.items() if k == key]:
                del bound[path]
        warm = _warmup_prefs(meta)
        if warm is not None:
            warm["accounts"] = [k for k in warm.get("accounts") or [] if k != key]
            if isinstance(warm.get("times"), dict):
                warm["times"].pop(key, None)
        auto = _warmup_auto_state(meta)
        if auto is not None:
            auto.pop(key, None)

    _mutate_studio_meta(_apply)
    _unlink_icon_cache(key)


def effective_display_name(key: str, alias: str = "") -> str:
    if alias:
        return alias
    return tr('الحساب الرئيسي (Main)') if key == MAIN_KEY else key


def short_account_label(snap: AccountSnapshot) -> str:
    """Compact label for Floating Switcher pills."""
    alias = get_profile_alias(snap.key)
    if alias:
        return alias[:14]
    if snap.is_main:
        return "Main"
    base = snap.display_name.split("@", 1)[0] if "@" in snap.display_name else snap.display_name
    return base[:14]


_EMAIL_RE = re.compile(r"([A-Za-z0-9._%+\-]+)@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")


def hide_emails(text: str) -> str:
    """`text` with every e-mail address cut to its name part: "name@…". Profile folders are often
    named after the account's address, and cladx output ends up in scripts and AI agents' logs."""
    return _EMAIL_RE.sub(r"\1@…", text)


def account_names(snap: AccountSnapshot) -> set[str]:
    """Every name an account answers to in cladx and the warm-up, casefolded: its folder, display
    name and short label, each also as cladx prints it (e-mail addresses cut by hide_emails)."""
    names = {snap.key, snap.display_name, short_account_label(snap)}
    names |= {hide_emails(n) for n in names}
    return {n.casefold() for n in names if n}


# --- Process & Window Mapping ---------------------------------------------- #
def _all_claude_process_tree() -> list[tuple[int, int, str, str]]:
    """Return (pid, parent_pid, exe_path, cmdline) for all claude.exe processes."""
    native = winproc.list_processes("claude.exe")
    if native is not None:
        return native
    try:
        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); "
                "Get-CimInstance Win32_Process -Filter \"Name='claude.exe'\" -ErrorAction Stop "
                "| ForEach-Object { \"$($_.ProcessId)|$($_.ParentProcessId)|$($_.ExecutablePath)|$($_.CommandLine)\" }",
            ],
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            creationflags=engine.NO_WINDOW,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []

    rows: list[tuple[int, int, str, str]] = []
    for line in out.splitlines():
        parts = line.split("|", 3)
        if len(parts) != 4:
            continue
        p_str, pp_str, exe_path, cmd = parts
        if p_str.strip().isdigit() and pp_str.strip().isdigit():
            rows.append((int(p_str), int(pp_str), exe_path.strip(), cmd))
    return rows


def map_running_profiles() -> tuple[dict[str, list[int]], list[int], dict[int, str]]:
    """Return (profile_pids, main_pids, pid_to_key) for Claude Desktop processes, however it was
    installed (engine.is_desktop_process); Claude Code's own claude.exe never counts."""
    engine.set_app(engine.CLAUDE, persist=False)
    roots = engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname
    procs = _all_claude_process_tree()

    profile_pids: dict[str, list[int]] = {}
    main_pids: list[int] = []
    pid_to_key: dict[int, str] = {}
    parent_map: dict[int, int] = {}

    for pid, ppid, exe_path, cmd in procs:
        parent_map[pid] = ppid
        if not engine.is_desktop_process(exe_path, engine.CLAUDE):
            continue
        data = engine._user_data_dir(cmd)
        if data is None:
            if "--type=" not in cmd.lower():
                main_pids.append(pid)
            pid_to_key[pid] = MAIN_KEY
        else:
            try:
                if os.path.normcase(os.path.abspath(str(data.parent))) == os.path.normcase(
                    os.path.abspath(str(roots))
                ):
                    key = data.name
                    if "--type=" not in cmd.lower():
                        profile_pids.setdefault(key, []).append(pid)
                    pid_to_key[pid] = key
            except OSError:
                pass

    # Propagate profile ownership to any child claude.exe helper process
    for pid, _, exe_path, _ in procs:
        if pid in pid_to_key or not engine.is_desktop_process(exe_path, engine.CLAUDE):
            continue
        cur = pid
        for _ in range(6):
            cur = parent_map.get(cur, 0)
            if not cur:
                break
            if cur in pid_to_key:
                pid_to_key[pid] = pid_to_key[cur]
                break

    return profile_pids, main_pids, pid_to_key


def account_running(key: str) -> bool:
    """True while any process of this account's Claude is left, whether or not a window shows: Claude's
    own X only hides it to the tray, and it still holds its session list there and saves it over the
    files. So this, never find_profile_windows, decides whether session files may be written. When
    Windows would not list the processes the answer is True: nothing is written on a guess."""
    try:
        profile_pids, main_pids = engine.running_instances(engine.CLAUDE)
    except engine.ProcessScanFailed:
        return True
    return bool(main_pids if key == MAIN_KEY else profile_pids.get(key))


def find_profile_windows(pid_to_key: dict[int, str] | None = None) -> dict[str, list[int]]:
    """Find the visible top-level Claude Desktop windows, grouped by account key: which window to
    show, name or badge. An account with none may still be running (account_running)."""
    if pid_to_key is None:
        _, _, pid_to_key = map_running_profiles()
    if not pid_to_key:
        return {}

    windows: dict[str, list[int]] = {}
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not _USER32.IsWindowVisible(hwnd):
            return True
        if _USER32.GetWindow(hwnd, _GW_OWNER):
            return True
        pid = wintypes.DWORD()
        _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        key = pid_to_key.get(pid.value)
        if not key:
            return True
        length = _USER32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        cls = ctypes.create_unicode_buffer(128)
        _USER32.GetClassNameW(hwnd, cls, 128)
        if cls.value == "Chrome_WidgetWin_1":
            windows.setdefault(key, []).append(int(hwnd))
        return True

    _USER32.EnumWindows(EnumWindowsProc(_callback), 0)
    return windows


def focus_hwnd(hwnd: int) -> bool:
    """Restore if minimized and reliably bring a Windows HWND to foreground."""
    if not hwnd or not _USER32.IsWindow(hwnd):
        return False
    if _USER32.IsIconic(hwnd):
        _USER32.ShowWindow(hwnd, _SW_RESTORE)
    else:
        _USER32.ShowWindow(hwnd, _SW_SHOW)

    fg = _USER32.GetForegroundWindow()
    fg_tid = _USER32.GetWindowThreadProcessId(fg, None) if fg else 0
    tgt_tid = _USER32.GetWindowThreadProcessId(hwnd, None)
    cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()

    attached_fg = False
    attached_tgt = False
    try:
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(_USER32.AttachThreadInput(cur_tid, fg_tid, True))
        if tgt_tid and tgt_tid != cur_tid:
            attached_tgt = bool(_USER32.AttachThreadInput(cur_tid, tgt_tid, True))
        _USER32.BringWindowToTop(hwnd)
        ok = bool(_USER32.SetForegroundWindow(hwnd))
        return ok
    finally:
        if attached_tgt:
            _USER32.AttachThreadInput(cur_tid, tgt_tid, False)
        if attached_fg:
            _USER32.AttachThreadInput(cur_tid, fg_tid, False)


# --- OAuth Live Usage & Email Fallback ------------------------------------ #
def read_oauth_token(userdata_dir: Path) -> str | None:
    """Read and decrypt Claude Desktop's oauth:tokenCacheV2 token in memory."""
    entry = _read_oauth_entry(userdata_dir)
    return entry.get("token") or entry.get("accessToken") if entry else None


def _read_oauth_entry(userdata_dir: Path) -> dict | None:
    """The token-cache entry the app signs in with (token, refreshExpiresAt, ...). Read-only:
    nothing here refreshes, rewrites or sends the token anywhere."""
    cfg_path = userdata_dir / "config.json"
    ls_path = userdata_dir / "Local State"
    if not cfg_path.is_file() or not ls_path.is_file():
        return None
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(cfg, dict):
        return None
    blobs = [
        v for k, v in sorted(cfg.items(), reverse=True)
        if k.startswith("oauth:tokenCache") and isinstance(v, str) and v
    ]
    if not blobs:
        return None
    try:
        key = usage._master_key(userdata_dir)
    except (OSError, ValueError, KeyError, TypeError):
        return None

    try:
        with usage._AesGcm(key) as gcm:
            for blob in blobs:
                try:
                    raw = base64.b64decode(blob)
                    if raw[:3] in (b"v10", b"v11"):
                        if len(raw) <= 31:
                            continue
                        plain = gcm.decrypt(raw[3:15], raw[15:-16], raw[-16:]).decode("utf-8", "ignore")
                    else:
                        plain = usage._dpapi_unprotect(raw).decode("utf-8", "ignore")
                    obj = json.loads(plain)
                    if not isinstance(obj, dict):
                        continue
                    for entry in obj.values():
                        if isinstance(entry, dict):
                            tok = entry.get("token") or entry.get("accessToken")
                            if isinstance(tok, str) and tok:
                                return entry
                except (OSError, ValueError, KeyError, TypeError):
                    continue
    except OSError:
        return None
    return None


_LOGIN_CACHE: dict[str, tuple[tuple[float, float], float]] = {}
_COOKIE_EXPIRY_LAST: dict[str, float] = {}


def _session_cookie_expiry(userdata_dir: Path) -> float:
    """Expiry (epoch s) of the claude.ai sessionKey cookie, read from the cookie database's
    metadata only: the value is never read or decrypted. 0 when unknown."""
    db = userdata_dir / "Network" / "Cookies"
    if not db.is_file():
        return 0.0
    key = str(db)
    try:
        # A running Claude holds the file exclusively; SQLite would retry for ~1.5 s before
        # failing, so check cheaply first and fall back to the last date read from it.
        with open(db, "rb"):
            pass
    except OSError:
        return _COOKIE_EXPIRY_LAST.get(key, 0.0)
    try:
        con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
        try:
            row = con.execute(
                "SELECT MAX(expires_utc) FROM cookies WHERE host_key IN ('claude.ai', '.claude.ai') "
                "AND name = 'sessionKey'"
            ).fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return _COOKIE_EXPIRY_LAST.get(key, 0.0)
    if not row or not row[0]:
        return 0.0
    expiry = row[0] / 1_000_000 - 11_644_473_600         # Chrome time (µs since 1601) -> Unix
    _COOKIE_EXPIRY_LAST[key] = expiry
    return expiry


def login_expiry(userdata_dir: Path | None) -> float:
    """When this account will need signing in again (epoch s), or 0 when unknown.

    The earlier of the app's refresh-token expiry and the claude.ai session cookie: either one
    running out means a new sign-in. Claude renews both while the account is used. Cached per
    file change, no network.
    """
    if userdata_dir is None:
        return 0.0
    files = (userdata_dir / "config.json", userdata_dir / "Network" / "Cookies")
    try:
        stamp = tuple(f.stat().st_mtime if f.is_file() else 0.0 for f in files)
    except OSError:
        return 0.0
    key = str(userdata_dir)
    with _OAUTH_LOCK:
        hit = _LOGIN_CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    candidates: list[float] = []
    entry = _read_oauth_entry(userdata_dir)
    refresh_ms = entry.get("refreshExpiresAt") if entry else None
    if isinstance(refresh_ms, (int, float)) and refresh_ms > 0:
        candidates.append(refresh_ms / 1000.0)
    cookie = _session_cookie_expiry(userdata_dir)
    if cookie > 0:
        candidates.append(cookie)
    result = min(candidates) if candidates else 0.0
    with _OAUTH_LOCK:
        _LOGIN_CACHE[key] = (stamp, result)
    return result


_USAGE_COOLDOWN_SECONDS = 45.0
CLOSED_ACCOUNT_REUSE_SECONDS = 30 * 60.0
_LAST_OAUTH_FETCH: dict[str, tuple[float, bool, str, list[tuple[str, float, str]], str]] = {}


def _oauth_get_json(url: str, access_token: str, timeout: float = 10.0) -> tuple[dict | None, int]:
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "anthropic-version": "2023-06-01",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": usage._UA,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
            return (data if isinstance(data, dict) else None), resp.status
    except urllib.error.HTTPError as exc:
        return None, exc.code
    except (urllib.error.URLError, OSError, ValueError):
        return None, 0


# After a failed read, wait before asking again: 3, 6, 12, 24, then 30 min. A signed-out account
# (401) waits the full 30 min. Retrying a failing endpoint every few minutes, around the clock,
# is exactly the traffic that gets noticed.
_BACKOFF_BASE_SECONDS = 180.0
_BACKOFF_MAX_SECONDS = 1800.0
_OAUTH_BACKOFF: dict[str, tuple[float, int, str, str]] = {}   # key -> (retry_at, failures, email, error)
_OAUTH_REFUSED: dict[str, str] = {}                            # key -> fingerprint of the token a 401 refused
_EMAIL_TTL_SECONDS = 6 * 3600.0
_OAUTH_EMAIL: dict[str, tuple[float, str, str]] = {}           # key -> (fetched_at, token fingerprint, email)

# The cool-down and back-off above live in memory, so every `cladx list` / `best` process would
# start from zero and ask again. enable_shared_usage_cache() (called by the app and by cladx, never
# by tests) mirrors them in data/usage_shared.json so all processes share one rhythm. Stored per
# account: when it was read, the rows, the e-mail, a back-off deadline and short SHA-256
# fingerprints of the token and of a refused one (to notice a new sign-in). Never the token itself.
_SHARED_CACHE: Path | None = None
_SHARED_LOCK = threading.Lock()


def enable_shared_usage_cache(reuse_seconds: float | None = None) -> None:
    global _SHARED_CACHE, _USAGE_COOLDOWN_SECONDS
    _SHARED_CACHE = engine.RUNTIME_DIR / "usage_shared.json"
    if reuse_seconds:
        _USAGE_COOLDOWN_SECONDS = float(reuse_seconds)


def _token_fp(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


def _shared_read() -> dict:
    if _SHARED_CACHE is None:
        return {}
    try:
        data = json.loads(_SHARED_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _shared_update(cache_key: str, **fields) -> None:
    if _SHARED_CACHE is None:
        return
    with _SHARED_LOCK:
        data = _shared_read()
        entry = data.get(cache_key) if isinstance(data.get(cache_key), dict) else {}
        entry.update(fields)
        data[cache_key] = entry
        try:
            _SHARED_CACHE.parent.mkdir(parents=True, exist_ok=True)
            tmp = _SHARED_CACHE.with_name(f"{_SHARED_CACHE.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, _SHARED_CACHE)
        except OSError:
            pass                                  # sharing is a courtesy; the read itself worked


def _load_shared_state(cache_key: str, now: float) -> None:
    """Seed this process's memory from the shared file (wall-clock times -> monotonic)."""
    entry = _shared_read().get(cache_key)
    if not isinstance(entry, dict):
        return
    wall = time.time()
    with _OAUTH_LOCK:
        at = entry.get("at")
        rows = entry.get("rows")
        if cache_key not in _LAST_OAUTH_FETCH and isinstance(at, (int, float)) and isinstance(rows, list):
            clean = [(str(r[0]), float(r[1]), str(r[2])) for r in rows
                     if isinstance(r, list) and len(r) == 3 and isinstance(r[1], (int, float))]
            _LAST_OAUTH_FETCH[cache_key] = (now - max(0.0, wall - at), True, str(entry.get("email") or ""), clean, "")
        retry = entry.get("retry_at")
        if cache_key not in _OAUTH_BACKOFF and isinstance(retry, (int, float)) and retry > wall:
            _OAUTH_BACKOFF[cache_key] = (now + (retry - wall), int(entry.get("fails") or 1),
                                         str(entry.get("email") or ""), str(entry.get("error") or ""))
        refused = entry.get("refused")
        if cache_key not in _OAUTH_REFUSED and isinstance(refused, str) and refused:
            _OAUTH_REFUSED[cache_key] = refused
        email_at, fp = entry.get("email_at"), entry.get("token")
        if cache_key not in _OAUTH_EMAIL and isinstance(email_at, (int, float)) and isinstance(fp, str)                 and entry.get("email"):
            _OAUTH_EMAIL[cache_key] = (now - max(0.0, wall - email_at), fp, str(entry["email"]))
_OAUTH_PLAN: dict[str, str] = {}                                # key -> plan label from the same profile call
_OAUTH_SUB_STATUS: dict[str, str] = {}                          # key -> organization.subscription_status


def plan_from_profile(prof: object) -> str:
    """Subscription label from /api/oauth/profile: "Pro", "Max 5x", "Ultra", "Team", "Enterprise"
    or "". Ultra is the name of Max 20x since 2026-10-30; an account may still answer with the old tier."""
    if not isinstance(prof, dict):
        return ""
    org = prof.get("organization") if isinstance(prof.get("organization"), dict) else {}
    acct = prof.get("account") if isinstance(prof.get("account"), dict) else {}
    kind = str(org.get("organization_type") or "").lower()
    tier = str(org.get("rate_limit_tier") or "").lower()
    if "enterprise" in kind:
        return "Enterprise"
    if "team" in kind:
        return "Team"
    if "ultra" in kind or "ultra" in tier or acct.get("has_claude_ultra"):
        return "Ultra"
    if "max" in kind or "max" in tier or acct.get("has_claude_max"):
        return "Ultra" if "20x" in tier else "Max 5x" if "5x" in tier else "Max"
    if "pro" in kind or acct.get("has_claude_pro"):
        return "Pro"
    if "free" in kind:
        return "Free"
    return ""


def _note_failure(cache_key: str, email: str, error: str, *, refused: str = "") -> None:
    """Start (or lengthen) the back-off. `refused`: the fingerprint of the token a 401 turned down.
    Until a request succeeds or the profile holds another token, the account counts as signed out."""
    with _OAUTH_LOCK:
        _, fails, _, _ = _OAUTH_BACKOFF.get(cache_key, (0.0, 0, "", ""))
        fails += 1
        delay = _BACKOFF_MAX_SECONDS if refused else min(
            _BACKOFF_MAX_SECONDS, _BACKOFF_BASE_SECONDS * 2 ** (fails - 1))
        _OAUTH_BACKOFF[cache_key] = (time.monotonic() + delay, fails, email, error)
        if refused:
            _OAUTH_REFUSED[cache_key] = refused
    _shared_update(cache_key, retry_at=time.time() + delay, fails=fails, email=email, error=error,
                   **({"refused": refused} if refused else {}))


def _forget_refusal(cache_key: str, refused: str) -> None:
    """The profile holds another token than the `refused` one: that token's back-off is not this one's,
    and its numbers may be another account's. What another process of the app has read with the new
    token since is taken over instead of asked for again."""
    with _OAUTH_LOCK:
        for memo in (_OAUTH_REFUSED, _OAUTH_BACKOFF, _LAST_OAUTH_FETCH):
            memo.pop(cache_key, None)
    entry = _shared_read().get(cache_key)
    if isinstance(entry, dict) and entry.get("refused") == refused:
        _shared_update(cache_key, refused="", retry_at=0, fails=0, error="", at=0, rows=None)
    _load_shared_state(cache_key, time.monotonic())


def _refusal(userdata_dir: Path | None) -> str:
    """"refused": claude.ai turned down the very token this profile still holds, here or in another
    process of the app. "renewed": it holds another one by now, not read yet. "": neither. No request."""
    if userdata_dir is None:
        return ""
    cache_key = str(userdata_dir)
    _load_shared_state(cache_key, time.monotonic())
    with _OAUTH_LOCK:
        refused = _OAUTH_REFUSED.get(cache_key)
    tok = read_oauth_token(userdata_dir) if refused else None
    if not tok:
        return ""
    return "refused" if _token_fp(tok) == refused else "renewed"


def signin_refused(userdata_dir: Path | None) -> bool:
    return _refusal(userdata_dir) == "refused"


def _token_lapsed(userdata_dir: Path) -> str:
    """What the saved token's own dates say. "": good. "renew": it ran out, as a closed account's does
    after some hours, and Claude renews it by itself once the account is opened. "over": it can no
    longer be renewed either, so it takes a new sign-in. No request."""
    entry = _read_oauth_entry(userdata_dir) or {}
    now_ms = time.time() * 1000.0
    ends, renewable = entry.get("expiresAt"), entry.get("refreshExpiresAt")
    if not isinstance(ends, (int, float)) or not 0 < ends < now_ms:
        return ""
    return "over" if isinstance(renewable, (int, float)) and 0 < renewable < now_ms else "renew"


def fetch_oauth_usage(userdata_dir: Path, *, bypass_cooldown: bool = False,
                      reuse_seconds: float = 0.0) -> tuple[bool, str, list[tuple[str, float, str]], str]:
    """Return (ok, email_or_label, rows, error_text) using oauth:tokenCacheV2.

    Successful reads are reused for 45 s, or `reuse_seconds` when that is longer; failed ones back
    off (see _note_failure), even when the user presses refresh. A refused token (401) is an error
    for as long as the profile holds it, never its last numbers; a new one is tried at once. A token
    that only ran out by its own date costs no request: opening the account renews it, and its last
    numbers stand until then. `error_text` is empty only when the profile has no OAuth token.
    """
    cache_key = str(userdata_dir)
    now = time.monotonic()
    _load_shared_state(cache_key, now)
    with _OAUTH_LOCK:
        cached = _LAST_OAUTH_FETCH.get(cache_key)
        backoff = _OAUTH_BACKOFF.get(cache_key)
        refused = _OAUTH_REFUSED.get(cache_key)
    if refused:
        cached = None
        tok = read_oauth_token(userdata_dir)
        if tok and _token_fp(tok) != refused:
            _forget_refusal(cache_key, refused)
            with _OAUTH_LOCK:
                cached = _LAST_OAUTH_FETCH.get(cache_key)
                backoff = _OAUTH_BACKOFF.get(cache_key)
    fresh_for = max(_USAGE_COOLDOWN_SECONDS, reuse_seconds)
    if not bypass_cooldown and cached is not None and (now - cached[0]) < fresh_for:
        return cached[1], cached[2], list(cached[3]), cached[4]
    if backoff is not None and now < backoff[0]:
        if cached is not None:
            return True, cached[2] or backoff[2], list(cached[3]), ""
        return False, backoff[2], [], backoff[3]

    tok = read_oauth_token(userdata_dir)
    if not tok:
        return False, "", [], ""
    fp = _token_fp(tok)
    lapsed = _token_lapsed(userdata_dir)
    if lapsed == "renew":
        if cached is not None:
            return True, cached[2], list(cached[3]), ""
        return False, "", [], tr('انتهى تسجيل الدخول — افتح الحساب مرة')
    if lapsed:
        err = tr('انتهت الجلسة — أعد تسجيل الدخول في نافذة هذا الحساب')
        _note_failure(cache_key, "", err, refused=fp)
        return False, "", [], err

    # The profile call only names the account, so it runs once per token and then every few
    # hours, not on every refresh: half the requests for the same numbers.
    with _OAUTH_LOCK:
        known = _OAUTH_EMAIL.get(cache_key)
    email, prof_code = "", 200
    if known is not None and known[1] == fp and (now - known[0]) < _EMAIL_TTL_SECONDS:
        email = known[2]
    else:
        prof, prof_code = _oauth_get_json(_OAUTH_PROFILE_URL, tok)
        if isinstance(prof, dict):
            acct = prof.get("account")
            if isinstance(acct, dict) and isinstance(acct.get("email"), str):
                email = acct["email"]
                with _OAUTH_LOCK:
                    _OAUTH_EMAIL[cache_key] = (now, fp, email)
                _shared_update(cache_key, email=email, email_at=time.time(), token=fp)
            plan = plan_from_profile(prof)
            org = prof.get("organization") if isinstance(prof.get("organization"), dict) else {}
            sub_status = str(org.get("subscription_status") or "").strip().lower()
            with _OAUTH_LOCK:
                if plan:
                    _OAUTH_PLAN[cache_key] = plan
                if sub_status:
                    _OAUTH_SUB_STATUS[cache_key] = sub_status
    if prof_code == 401:
        err = tr('انتهت الجلسة — أعد تسجيل الدخول في نافذة هذا الحساب')
        _note_failure(cache_key, email, err, refused=fp)
        return False, email, [], err

    u, code = _oauth_get_json(_OAUTH_USAGE_URL, tok)
    if not isinstance(u, dict):
        if code == 401:
            err = tr('انتهت الجلسة — أعد تسجيل الدخول في نافذة هذا الحساب')
            _note_failure(cache_key, email, err, refused=fp)
            return False, email, [], err
        if code == 429 or prof_code == 429:
            # a strict endpoint throttle, not a ban: back off and keep showing the last numbers
            err = tr('محدود مؤقتاً (429) من نقطة القياس — جرّب بعد دقيقة')
            _note_failure(cache_key, email, err)
            if cached is not None:
                return True, cached[2] or email, list(cached[3]), ""
            return False, email, [], err
        err = tr('تعذر جلب الاستخدام عبر OAuth')
        _note_failure(cache_key, email, err)
        return False, email, [], err

    rows: list[tuple[str, float, str]] = []
    for label, key in (("5h", "five_hour"), ("7d", "seven_day")):
        node = u.get(key)
        if not isinstance(node, dict):
            continue
        pct = usage._percent(node.get("utilization"))
        if pct is not None:
            rows.append((label, pct, usage.reset_minute(node.get("resets_at"))))
    with _OAUTH_LOCK:
        _LAST_OAUTH_FETCH[cache_key] = (now, True, email, list(rows), "")
        _OAUTH_BACKOFF.pop(cache_key, None)
        _OAUTH_REFUSED.pop(cache_key, None)
    _shared_update(cache_key, at=time.time(), rows=[list(r) for r in rows], email=email,
                   retry_at=0, fails=0, error="", refused="")
    return True, email, rows, ""


def detect_signed_in_hint(userdata_dir: Path | None) -> bool:
    """Fast local check (no network) whether a profile holds real auth material."""
    if userdata_dir is None or not userdata_dir.is_dir():
        return False
    if usage.claude_oauth_saved(userdata_dir / "config.json"):
        return True
    if read_oauth_token(userdata_dir):
        return True
    try:
        _, sess, _ = usage._read_session(userdata_dir)
        return bool(sess)
    except Exception:
        return False


# --- Account Listing & Refresh --------------------------------------------- #
def list_account_snapshots(
    *,
    fetch_usage: bool = False,
    use_disk_cache: bool = True,
) -> list[AccountSnapshot]:
    """List Main + all isolated Claude profiles with running state & optional live usage.

    A window whose reset time has passed comes back renewed (usage.renewed_rows) for every caller:
    the window, cladx and warm-up never act on a closed account's old 100% after it renewed."""
    snapshots = _list_account_snapshots(fetch_usage=fetch_usage, use_disk_cache=use_disk_cache)
    now = time.time()
    for snap in snapshots:
        if snap.rows:
            snap.rows = usage.renewed_rows(snap.rows, now)
    return snapshots


def _list_account_snapshots(*, fetch_usage: bool, use_disk_cache: bool) -> list[AccountSnapshot]:
    engine.set_app(engine.CLAUDE, persist=False)
    profile_pids, main_pids, pid_to_key = map_running_profiles()
    windows = find_profile_windows(pid_to_key)

    main_slot = engine.default_slot_dir(engine.CLAUDE)
    snapshots: list[AccountSnapshot] = [
        AccountSnapshot(
            key=MAIN_KEY,
            display_name=effective_display_name(MAIN_KEY, get_profile_alias(MAIN_KEY)),
            is_main=True,
            profile_dir=main_slot,
            userdata_dir=main_slot,
            color_hex=get_profile_color(MAIN_KEY),
            running=bool(main_pids),
            pids=main_pids,
            window_count=len(windows.get(MAIN_KEY, [])),
            window_handles=windows.get(MAIN_KEY, []),
            signed_in=detect_signed_in_hint(main_slot),
            status_note=tr('محمي'),
        )
    ]

    for prof in engine.list_profiles(engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname):
        ud = engine.claude_profile_userdata(prof)
        pids = profile_pids.get(prof.name, [])
        wh = windows.get(prof.name, [])
        snapshots.append(
            AccountSnapshot(
                key=prof.name,
                display_name=effective_display_name(prof.name, get_profile_alias(prof.name)),
                is_main=False,
                profile_dir=prof,
                userdata_dir=ud,
                color_hex=get_profile_color(prof.name),
                running=bool(pids),
                pids=pids,
                window_count=len(wh),
                window_handles=wh,
                signed_in=detect_signed_in_hint(ud),
                status_note=tr('معزول'),
            )
        )

    for snap in snapshots:
        if snap.signed_in:
            snap.login_expires = login_expiry(snap.userdata_dir)
    _apply_saved_labels(snapshots)

    if not fetch_usage:
        for snap in snapshots:
            state = _refusal(snap.userdata_dir)
            snap.login_issue, snap.login_renewed = "Session expired" if state == "refused" else "", state == "renewed"
        if not use_disk_cache:
            return snapshots
        cached_targets: dict[str | None, tuple[str, Path]] = {}
        for snap in snapshots:
            if snap.profile_dir is not None:
                cached_targets[None if snap.is_main else snap.key] = (snap.display_name, snap.profile_dir)
        loaded = usage.load_quotas("claude", cached_targets)
        for snap in snapshots:
            u = loaded.get(None if snap.is_main else snap.key)
            if u and u.ok and not snap.login_issue:
                snap.rows = u.rows
                snap.signed_in = True
                snap.usage_fetched = True
                if u.account and u.account != "—":
                    snap.account_label = u.account
        return snapshots

    # 1) Query OAuth usage concurrently across all ready profiles. A closed account is asked at most
    #    every CLOSED_ACCOUNT_REUSE_SECONDS: only use on another device could change its numbers.
    oauth_results: dict[int, tuple[bool, str, list[tuple[str, float, str]], str]] = {}
    oauth_indices = [i for i, s in enumerate(snapshots) if s.userdata_dir is not None and s.userdata_dir.is_dir()]
    if oauth_indices:
        with ThreadPoolExecutor(max_workers=min(4, len(oauth_indices))) as pool:
            futs = {pool.submit(fetch_oauth_usage, snapshots[i].userdata_dir,
                                reuse_seconds=0.0 if snapshots[i].running else CLOSED_ACCOUNT_REUSE_SECONDS): i
                    for i in oauth_indices}
            for fut, idx in futs.items():
                try:
                    oauth_results[idx] = fut.result()
                except Exception:
                    oauth_results[idx] = (False, "", [], "")

    cookie_fallback_targets: list[tuple[str, Path]] = []
    cookie_fallback_snaps: list[AccountSnapshot] = []
    for idx, snap in enumerate(snapshots):
        res = oauth_results.get(idx)
        if res is not None:
            ok, email, rows, err = res
            if email and not snap.account_label:
                snap.account_label = email
            if ok:
                snap.signed_in = True
                snap.rows = rows
                snap.usage_error = ""
                snap.usage_fetched = True
                continue
            if err:
                # the account has an OAuth token and the server answered with an error: do not
                # retry the same account through claude.ai cookies on top of it
                snap.usage_error = err
                if signin_refused(snap.userdata_dir):
                    snap.login_issue = "Session expired"
                continue
        if snap.profile_dir is not None and snap.profile_dir.is_dir():
            cookie_fallback_targets.append((snap.display_name, snap.profile_dir))
            cookie_fallback_snaps.append(snap)

    # 2) Cookie store fallback only for accounts without readable oauth:tokenCacheV2
    if cookie_fallback_targets:
        results = usage.fetch_all(cookie_fallback_targets, "claude")
        for snap, res in zip(cookie_fallback_snaps, results):
            if res.ok:
                snap.signed_in = True
                snap.rows = res.rows
                snap.usage_fetched = True
                if res.account and res.account != "—":
                    snap.account_label = res.account
                snap.usage_error = ""
            else:
                snap.login_issue = res.login_issue
                snap.usage_error = snap.usage_error or res.error

    _remember_plans(snapshots)
    return snapshots


def _apply_saved_labels(snapshots: list[AccountSnapshot]) -> None:
    """The user's notes and the last known plan of each account (no network)."""
    meta = load_studio_meta()
    notes = meta.get("notes") if isinstance(meta.get("notes"), dict) else {}
    plans = meta.get("plans") if isinstance(meta.get("plans"), dict) else {}
    for snap in snapshots:
        key = MAIN_KEY if snap.is_main else snap.key
        note, plan = notes.get(key), plans.get(key)
        snap.user_note = note.strip() if isinstance(note, str) else ""
        snap.plan = plan if isinstance(plan, str) else ""
    _apply_subscriptions(snapshots, meta)


def _remember_plans(snapshots: list[AccountSnapshot]) -> None:
    """Keep the plans the profile calls just read, so the badge shows before the next fetch too."""
    found: dict[str, str] = {}
    states: dict[str, str] = {}
    with _OAUTH_LOCK:
        for snap in snapshots:
            ud = str(snap.userdata_dir) if snap.userdata_dir is not None else None
            store = MAIN_KEY if snap.is_main else snap.key
            plan = _OAUTH_PLAN.get(ud) if ud else None
            if plan:
                snap.plan = plan
                found[store] = plan
            state = _OAUTH_SUB_STATUS.get(ud) if ud else None
            if state:
                states[store] = state
    meta = load_studio_meta()
    old_plans = meta.get("plans") if isinstance(meta.get("plans"), dict) else {}
    old_states = meta.get("sub_status") if isinstance(meta.get("sub_status"), dict) else {}
    if not any(old_plans.get(k) != v for k, v in found.items()) \
            and not any(old_states.get(k) != v for k, v in states.items()):
        if states:
            _apply_subscriptions(snapshots, meta)
        return

    def _apply(meta: dict) -> None:
        for name, values in (("plans", found), ("sub_status", states)):
            node = meta.get(name)
            if not isinstance(node, dict):
                node = meta[name] = {}
            node.update(values)

    _apply_subscriptions(snapshots, _mutate_studio_meta(_apply))


# --- Subscription dates ----------------------------------------------------- #
# claude.ai's billing page knows when each plan renews or stops (usage.fetch_subscription). A date
# changes about once a month, so each account is asked at most twice a day, and a failed read (Claude
# open with no cached session yet, signed out, server error) waits a few hours. Results live in
# studio_meta.json "subs"; the owner's own date for an account ("sub_manual", set from the account
# menu, e.g. for a plan bought for a fixed term) always wins over claude.ai's.
_SUB_TTL_SECONDS = 12 * 3600
_SUB_RETRY_SECONDS = 3 * 3600
_SUB_LOCAL_RETRY_SECONDS = 600
# An account that has never given a date at all is almost always one just added: its Claude has
# been open since sign-in, and a running Claude holds its cookie store shut, so every look costs
# nothing and fails locally. Look again every minute and a half, and the date is there within
# moments of that window closing instead of hours later.
_SUB_MISSING_RETRY_SECONDS = 90
# Cloudflare's "Just a moment..." check in front of claude.ai comes and goes on its own, one request
# in several. It is not the account's answer, so it waits minutes, not the 3 hours of a real error:
# 10 for an account that has no date yet, 30 for one that has.
_SUB_CHALLENGE_RETRY_SECONDS = 600
_SUB_CHALLENGE_KNOWN_RETRY_SECONDS = 1800


def _subscription_never_read(entry: object) -> bool:
    """True when claude.ai has never answered for this account: no date was ever saved."""
    if not isinstance(entry, dict):
        return True
    at = entry.get("at")
    return not (isinstance(at, (int, float)) and at > 0)


def _subscription_due(entry: object, now: float) -> bool:
    if not isinstance(entry, dict):
        return True
    at = entry.get("at") if isinstance(entry.get("at"), (int, float)) else 0.0
    tried = entry.get("tried") if isinstance(entry.get("tried"), (int, float)) else 0.0
    ends = entry.get("ends") if isinstance(entry.get("ends"), (int, float)) else 0.0
    # a store that was locked or empty cost no request: look again soon (e.g. once Claude closes)
    local = entry.get("error") in ("locked", "absent", "unreadable")
    wait = _SUB_LOCAL_RETRY_SECONDS if local else _SUB_RETRY_SECONDS
    if local and _subscription_never_read(entry):
        wait = _SUB_MISSING_RETRY_SECONDS
    if entry.get("error") == usage.CHALLENGE:                 # it keeps coming back: wait twice as long
        first = _SUB_CHALLENGE_RETRY_SECONDS if _subscription_never_read(entry) else _SUB_CHALLENGE_KNOWN_RETRY_SECONDS
        fails = entry.get("fails") if isinstance(entry.get("fails"), int) and entry.get("fails") > 0 else 1
        wait = min(_SUB_RETRY_SECONDS, first * 2 ** min(fails - 1, 8))
    if now - tried < wait:
        return False
    if ends and ends < now and now - at > 3600:          # the date just passed: read the next one
        return True
    return now - at >= _SUB_TTL_SECONDS


def days_until(when: float, now: float | None = None) -> int:
    """Calendar days from today to the day of `when` (local time): 0 = today, -1 = yesterday."""
    import datetime as _dt
    now = time.time() if now is None else now
    return (_dt.date.fromtimestamp(when) - _dt.date.fromtimestamp(now)).days


def manual_end_epoch(text: str) -> float:
    """The end of the day `text` ("YYYY-MM-DD") names, local time; 0 when it is not a date."""
    import datetime as _dt
    try:
        day = _dt.date.fromisoformat(text.strip())
    except (AttributeError, ValueError):
        return 0.0
    return _dt.datetime(day.year, day.month, day.day, 23, 59, 59).timestamp()


def get_subscription_end(key: str) -> str:
    node = load_studio_meta().get("sub_manual")
    value = node.get(key) if isinstance(node, dict) else None
    return value if isinstance(value, str) and manual_end_epoch(value) else ""


def set_subscription_end(key: str, text: str) -> str:
    """Save the owner's own end date ("YYYY-MM-DD"; "" removes it). Returns what was saved."""
    clean = text.strip()
    if clean and not manual_end_epoch(clean):
        raise ValueError(clean)

    def _apply(meta: dict) -> None:
        node = meta.get("sub_manual")
        if not isinstance(node, dict):
            node = meta["sub_manual"] = {}
        if clean:
            node[key] = clean
        else:
            node.pop(key, None)

    _mutate_studio_meta(_apply)
    return clean


def _apply_subscriptions(snapshots: list[AccountSnapshot], meta: dict) -> None:
    subs = meta.get("subs") if isinstance(meta.get("subs"), dict) else {}
    manual = meta.get("sub_manual") if isinstance(meta.get("sub_manual"), dict) else {}
    states = meta.get("sub_status") if isinstance(meta.get("sub_status"), dict) else {}
    for snap in snapshots:
        store = MAIN_KEY if snap.is_main else snap.key
        entry = subs.get(store) if isinstance(subs.get(store), dict) else {}
        state = states.get(store)
        snap.sub_status = str(entry.get("status") or (state if isinstance(state, str) else "") or "")
        own = manual.get(store)
        own_end = manual_end_epoch(own) if isinstance(own, str) else 0.0
        if own_end:
            snap.sub_ends, snap.sub_renews, snap.sub_manual, snap.sub_wait = own_end, False, True, ""
            continue
        ends = entry.get("ends")
        snap.sub_ends = float(ends) if isinstance(ends, (int, float)) and ends > 0 else 0.0
        snap.sub_renews = bool(entry.get("renews")) and snap.sub_ends > 0
        if snap.sub_renews and state in ("canceled", "cancelled") and (snap.plan or "").lower() == "free":
            # The renewal saved while it was paid never came: the plan stopped, and its billing page
            # no longer answers. When is not known, only that it was still running at the last read.
            snap.sub_renews = False
            snap.sub_ends = min(snap.sub_ends, float(entry.get("at") or 0.0) or snap.sub_ends)
        snap.sub_manual = False
        snap.sub_wait = "" if snap.sub_ends else str(entry.get("error") or "")


def refresh_subscriptions(snapshots: list[AccountSnapshot], *, now: float | None = None,
                          fetch=None, missing_only: bool = False) -> int:
    """Ask claude.ai for the dates of every signed-in account whose saved ones are stale, then put
    the (new or saved) dates on the snapshots. Returns how many accounts were asked.

    `missing_only`: just the accounts that have no date at all (a newly added one). Each look at
    those costs nothing while their Claude is open — the cookie store is shut, so no request even
    leaves — which is why the fast poll may call it."""
    now = time.time() if now is None else now
    fetch = fetch or usage.fetch_subscription
    meta = load_studio_meta()
    subs = meta.get("subs") if isinstance(meta.get("subs"), dict) else {}
    due = [s for s in snapshots
           if s.signed_in and s.userdata_dir is not None and s.userdata_dir.is_dir()
           and (not missing_only or _subscription_never_read(subs.get(MAIN_KEY if s.is_main else s.key)))
           and _subscription_due(subs.get(MAIN_KEY if s.is_main else s.key), now)]
    if not due:
        _apply_subscriptions(snapshots, meta)
        return 0
    results: dict[str, tuple[dict | None, str]] = {}
    with ThreadPoolExecutor(max_workers=min(2, len(due))) as pool:     # no burst of requests at once
        futs = {MAIN_KEY if s.is_main else s.key: pool.submit(fetch, s.userdata_dir) for s in due}
        for store, fut in futs.items():
            try:
                results[store] = fut.result()
            except Exception as exc:                    # one account must never break the refresh
                results[store] = (None, type(exc).__name__)

    def _apply(meta: dict) -> None:
        node = meta.get("subs")
        if not isinstance(node, dict):
            node = meta["subs"] = {}
        for store, (parsed, error) in results.items():
            entry = node.get(store) if isinstance(node.get(store), dict) else {}
            if parsed is not None:
                entry = {"status": parsed.get("status", ""), "ends": float(parsed.get("ends") or 0.0),
                         "renews": bool(parsed.get("renews")), "at": now}
            else:
                fails = int(entry.get("fails") or 0) + 1 if error == entry.get("error") else 1
                entry = dict(entry, tried=now, error=error, fails=fails)
            node[store] = entry

    _apply_subscriptions(snapshots, _mutate_studio_meta(_apply))
    return len(due)


# --- Launch, Focus, Safe Sign-In & Protection ------------------------------ #
def _relaunch_cmd_for_profile(key: str) -> str:
    target, args = engine._launcher_invocation(key, app=engine.CLAUDE)
    return f'"{target}" {args}'


def _stamp_open_windows(key: str, windows: dict[str, list[int]] | None = None) -> None:
    if key == MAIN_KEY:
        return
    if windows is None:
        windows = find_profile_windows()
    hwnds = windows.get(key, [])
    if not hwnds:
        return
    color = get_profile_color(key)
    relaunch = _relaunch_cmd_for_profile(key)
    try:
        icon = ensure_profile_icon(key)
    except Exception:
        icon = None
    for hwnd in hwnds:
        taskbar_tagger.stamp_window_identity(hwnd, key, color, relaunch, icon_path=icon)
    ensure_profile_shortcut(key)


def _stamp_when_ready(key: str) -> None:
    stamped = False
    for _ in range(24):
        time.sleep(0.25)
        w = find_profile_windows()
        if w.get(key):
            _stamp_open_windows(key, w)
            if not stamped:
                stamped = True
                time.sleep(1.2)
                _stamp_open_windows(key)
            return


def stamp_open_account_windows(key: str) -> None:
    """Re-stamp visible taskbar icon & identity for an already-open profile window."""
    if key != MAIN_KEY:
        threading.Thread(target=_stamp_open_windows, args=(key,), daemon=True).start()


def raise_account_window(key: str) -> bool:
    """Bring this account's own Claude window to the front, starting nothing.

    Used when a notice about one account is clicked: the window that notice is about comes forward,
    not whichever Claude window happened to be in front."""
    for hwnd in find_profile_windows().get(key) or []:
        if hwnd and focus_hwnd(hwnd):
            return True
    return False


def minimize_other_accounts(active_key: str, windows: dict[str, list[int]] | None = None) -> int:
    """Gently minimize other Claude windows when focusing `active_key` (never closes them)."""
    if windows is None:
        windows = find_profile_windows()
    minimized = 0
    for other_key, hwnds in windows.items():
        if other_key == active_key:
            continue
        for hwnd in hwnds:
            if hwnd and _USER32.IsWindow(hwnd) and not _USER32.IsIconic(hwnd):
                _USER32.ShowWindow(hwnd, _SW_MINIMIZE)
                minimized += 1
    return minimized


def focus_or_launch_account(key: str, *, minimize_others: bool | None = None, stamp: bool = True) -> str:
    """Focus visible Claude window for `key`, or wake/launch the official binary. `stamp` False leaves
    the window's taskbar identity to the studio: the caller ends at once, and its icons would with it."""
    engine.set_app(engine.CLAUDE, persist=False)
    if minimize_others is None:
        minimize_others = bool(get_studio_pref("auto_minimize_others", True))

    windows = find_profile_windows()
    hwnds = windows.get(key, [])
    if hwnds:
        if focus_hwnd(hwnds[0]):
            if minimize_others:
                minimize_other_accounts(key, windows)
            if stamp:
                stamp_open_account_windows(key)    # off the UI thread: may write a shortcut once
            return "focused"

    if minimize_others:
        minimize_other_accounts(key, windows)

    if key == MAIN_KEY:
        engine.launch_default_slot()
        return "launched"

    engine.launch_account(key)
    if stamp:
        threading.Thread(target=_stamp_when_ready, args=(key,), daemon=True).start()
    return "launched"


@claude_hold.guarded
def restart_account(key: str, between: Callable[[], object] | None = None) -> None:
    """Safely close and relaunch an isolated account window (Main is protected).

    `between` runs while the window is closed: a change to its session files made then is
    what it loads, and nothing it still held in memory can write over it."""
    if key == MAIN_KEY:
        raise ValueError(tr('حماية: لا نعيد تشغيل الحساب الرئيسي تلقائياً.'))
    pids = _account_pids(key)
    close_account(key)
    deadline = time.monotonic() + 8.0          # the profile lock is held until every process is gone
    while time.monotonic() < deadline and any(_pid_alive(p) for p in pids):
        time.sleep(0.2)
    try:
        if between is not None:
            between()
    finally:
        focus_or_launch_account(key, minimize_others=False)


_restarting: set[str] = set()
_restarting_lock = threading.Lock()


def restart_account_async(key: str, on_error: Callable[[str], None] | None = None,
                          between: Callable[[], object] | None = None,
                          then: Callable[[], object] | None = None) -> bool:
    """Run restart_account on a worker thread so the UI never freezes during the close waits
    (up to ~20 s: grace, sign-in save, profile lock). A second click while one runs is ignored.
    `then` runs on that thread once the window is relaunched (see front_again).
    Returns False when a restart of this account is already under way."""
    if key == MAIN_KEY:
        raise ValueError(tr('حماية: لا نعيد تشغيل الحساب الرئيسي تلقائياً.'))
    with _restarting_lock:
        if key in _restarting:
            return False
        _restarting.add(key)

    def run() -> None:
        try:
            restart_account(key, between)
            if then is not None:
                then()
        except Exception as exc:              # reported, never raised into a dead thread
            if on_error is not None:
                on_error(str(exc))
        finally:
            with _restarting_lock:
                _restarting.discard(key)

    threading.Thread(target=run, name=f"restart-{key}", daemon=True).start()
    return True


def account_bottleneck(snap: AccountSnapshot) -> tuple[float, str, str]:
    """Return (highest_pct, window_label, reset_iso) across 5h/7d windows."""
    best: tuple[float, str, str] = (-1.0, "", "")
    for lbl, pct, rst in snap.rows:
        if pct > best[0] or (pct == best[0] and lbl == "7d"):
            best = (float(pct), lbl, rst)
    return best


def plan_inactive(snap: AccountSnapshot, now: float | None = None) -> str:
    """Why an account cannot carry work now, or "" when it can:
    "ended": its plan or trial stopped on a date that has passed and does not renew;
    "free": no paid plan (no Claude Code, small limits), so its 0% is not room.
    Only what is read or set for it counts: an unknown plan or date is never inactive."""
    ends = float(getattr(snap, "sub_ends", 0.0) or 0.0)
    if ends and not getattr(snap, "sub_renews", False) and ends <= (time.time() if now is None else now):
        return "ended"
    if str(getattr(snap, "plan", "") or "").strip().lower() == "free":
        return "free"
    return ""


def pick_best_account(snapshots: list[AccountSnapshot]) -> AccountSnapshot | None:
    """Recommend the signed-in account with the most remaining quota headroom. An ended or free
    account (plan_inactive) is never recommended: it shows 0% because it cannot be used. Nor is one
    whose sign-in was refused: its last numbers may still be known, but it would open on a sign-in."""
    candidates: list[tuple[tuple[int, float, float, int], AccountSnapshot]] = []
    for s in snapshots:
        if not s.signed_in or not s.rows or plan_inactive(s) or getattr(s, "login_issue", ""):
            continue
        p5 = next((float(p) for l, p, _ in s.rows if l == "5h"), 0.0)
        p7 = next((float(p) for l, p, _ in s.rows if l == "7d"), 0.0)
        worst = max(p5, p7)
        if worst >= 98.0:
            continue
        # Rank by lowest bottleneck usage, preferring already-open windows on ties
        score = (0 if worst < 80.0 else 1, round(worst, 1), round(p5, 1), 0 if s.running else 1)
        candidates.append((score, s))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def ensure_studio_app_ico() -> Path:
    """Create data/icons/_studio_app.ico from Codex-generated emblem if available."""
    icon_path = _icon_cache_path("_studio_app")
    emblem = paths.RESOURCES / "assets" / "studio_emblem.png"
    if emblem.is_file():
        need_rebuild = not icon_path.is_file() or emblem.stat().st_mtime > icon_path.stat().st_mtime
        if need_rebuild:
            try:
                from PySide6.QtCore import QBuffer, QIODevice, Qt
                from PySide6.QtGui import QImage

                img = QImage(str(emblem))
                if not img.isNull():
                    frames: list[tuple[int, bytes]] = []
                    for size in (16, 24, 32, 48, 64, 128, 256):
                        scaled = img.scaled(
                            size,
                            size,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                        buf = QBuffer()
                        buf.open(QIODevice.OpenModeFlag.WriteOnly)
                        scaled.save(buf, "PNG")
                        frames.append((size, bytes(buf.data())))
                    icon_path.parent.mkdir(parents=True, exist_ok=True)
                    icon_path.write_bytes(taskbar_tagger._encode_png_ico(frames))
                    return icon_path
            except Exception:
                pass
    if not icon_path.is_file():
        taskbar_tagger.generate_profile_icon("Claude", taskbar_tagger.PROFILE_PALETTE[0], icon_path)
    return icon_path


STUDIO_APP_ID = "Nitax.ClaudeAccountStudio"   # same ID the window stamps (studio_ui); kept across the
                                              # rename so existing taskbar pins keep working
_LEGACY_NAMES = ("Claude Account Studio",)    # Start Menu entries written before the rename

def _write_shortcut(lnk_path: Path, target: str, args: str, workdir: str, icon: str, app_id: str) -> Path:
    """Write a .lnk that carries `app_id`. Windows maps an AUMID to its icon through such a shortcut;
    without one the taskbar keeps showing pythonw.exe's icon. In-process, no PowerShell (shell_link)."""
    return shell_link.write_shortcut(lnk_path, target, args=args, workdir=workdir, icon=icon, app_id=app_id)


def studio_launch() -> tuple[str, str, str]:
    """(program, arguments, working folder) that start the studio without a console window.

    Built app (PyInstaller): the .exe itself. From source: pythonw.exe + studio.pyw.
    """
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return str(exe), "", str(exe.parent)
    studio_dir = paths.ROOT
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    target = str(pythonw if pythonw.is_file() else Path(sys.executable))
    return target, f'"{studio_dir / "studio.pyw"}"', str(studio_dir)


def studio_command_line(*extra: str) -> str:
    target, args, _ = studio_launch()
    return " ".join(part for part in (f'"{target}"', args, *extra) if part)


def _write_studio_shortcut(lnk_path: Path) -> Path:
    """Write a shortcut that launches the studio silently and carries its taskbar identity."""
    target, args, workdir = studio_launch()
    return _write_shortcut(lnk_path, target, args, workdir, str(ensure_studio_app_ico()), STUDIO_APP_ID)


def _programs_dir() -> Path:
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def profile_shortcut_path(key: str) -> Path:
    return _programs_dir() / APP_NAME / f"Claude - {key}.lnk"


def _same_file(a: str, b: str) -> bool:
    if os.path.normcase(a) == os.path.normcase(b):
        return True
    try:
        return os.path.samefile(a, b)          # one of them in its short 8.3 form
    except OSError:
        return False


def _opens(lnk: Path, target: str, args: str) -> bool:
    """Whether a shortcut starts `target` with `args`."""
    try:
        have, have_args = shell_link.read_shortcut(lnk)
    except OSError:
        return False
    return have_args == args and _same_file(have, target)


def ensure_profile_shortcut(key: str) -> Path | None:
    """Start Menu shortcut with the profile's AppUserModelID and colored icon.

    Windows takes a taskbar button's icon from the shortcut that carries the window's AUMID,
    so this is what puts each account's color on the taskbar (and in Start search). Rewritten
    only when missing, older than the icon, or starting something else than it should now.
    """
    if os.name != "nt" or key == MAIN_KEY:
        return None
    try:
        icon = ensure_profile_icon(key)
        lnk = profile_shortcut_path(key)
        if lnk.is_file() and lnk.stat().st_mtime >= icon.stat().st_mtime \
                and _opens(lnk, *engine._launcher_invocation(key, app=engine.CLAUDE)):
            return lnk
        written = _write_profile_shortcut(lnk, key, icon)
        taskbar_tagger.refresh_shell_icons()           # the taskbar button takes its icon from here
        return written
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _write_profile_shortcut(lnk: Path, key: str, icon: Path) -> Path:
    target, args = engine._launcher_invocation(key, app=engine.CLAUDE)
    return _write_shortcut(lnk, target, args, str(engine.PROJECT_DIR), str(icon), taskbar_tagger.aumid_for_profile(key))


def _taskbar_pins_dir() -> Path:
    return (Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Internet Explorer" / "Quick Launch"
            / "User Pinned" / "TaskBar")


_OLD_LAUNCHER_ARGS = re.compile(r'--app=claude "([^"]+)"$')


def refresh_profile_shortcuts() -> int:
    """Once per start: the accounts' Start menu shortcuts and taskbar pins that start something else than
    they should now are pointed at the right program. Up to 1.0.22 they started launcher.exe (launcher.pyw
    from source), which neither the installed app nor the public source holds. A pin is Windows' own copy
    of the window's relaunch command, so only one that names this app's old launcher is touched.
    Nothing is added. Returns how many were rewritten."""
    keys = {p.name for p in engine.list_profiles(engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname)}
    stale = [(lnk, key) for key in sorted(keys) if (lnk := profile_shortcut_path(key)).is_file()
             and not _opens(lnk, *engine._launcher_invocation(key, app=engine.CLAUDE))]
    pins = _taskbar_pins_dir()
    for lnk in sorted(pins.glob("*.lnk")) if pins.is_dir() else ():
        try:
            target, args = shell_link.read_shortcut(lnk)
        except OSError:
            continue
        old = _OLD_LAUNCHER_ARGS.search(args)
        ours = _same_file(target, str(engine.LAUNCHER_EXE)) or f'"{engine.LAUNCHER}"'.lower() in args.lower()
        if old and ours and old.group(1) in keys and not _opens(lnk, *engine._launcher_invocation(old.group(1), app=engine.CLAUDE)):
            stale.append((lnk, old.group(1)))
    done = 0
    for lnk, key in stale:
        try:
            _write_profile_shortcut(lnk, key, ensure_profile_icon(key))
            done += 1
        except (OSError, ValueError):
            continue
    if done:
        taskbar_tagger.refresh_shell_icons()
    return done


def remove_profile_shortcut(key: str) -> None:
    try:
        profile_shortcut_path(key).unlink(missing_ok=True)
    except OSError:
        pass


def start_menu_shortcut_path() -> Path:
    return _programs_dir() / f"{APP_NAME}.lnk"


def _remove_legacy_shortcuts() -> None:
    """Drop Start Menu entries made under an old app name (only our own .lnk files)."""
    for name in _LEGACY_NAMES:
        try:
            (_programs_dir() / f"{name}.lnk").unlink(missing_ok=True)
            folder = _programs_dir() / name
            if folder.is_dir():
                for lnk in folder.glob("Claude - *.lnk"):
                    lnk.unlink(missing_ok=True)
                folder.rmdir()                      # fails (kept) if anything else is inside
        except OSError:
            pass


def ensure_start_menu_shortcut() -> Path | None:
    """Keep a Start Menu shortcut with the studio's AUMID, so the taskbar shows the studio icon.

    Rewritten only when missing or older than the icon / this file.
    """
    if os.name != "nt":
        return None
    _remove_legacy_shortcuts()
    lnk = start_menu_shortcut_path()
    try:
        icon = ensure_studio_app_ico()
        newest = max(icon.stat().st_mtime, Path(__file__).stat().st_mtime)
        if lnk.is_file() and lnk.stat().st_mtime >= newest:
            return lnk
        return _write_studio_shortcut(lnk)
    except (OSError, subprocess.SubprocessError):
        return None


def create_desktop_shortcut() -> Path:
    """Create a clean Windows Desktop shortcut launching the studio silently."""
    import install_core

    return _write_studio_shortcut(install_core.desktop_dir() / f"{APP_NAME}.lnk")


def create_safe_profile(name: str, color_hex: str | None = None) -> Path:
    """Create a named isolated profile without touching Main."""
    engine.set_app(engine.CLAUDE, persist=False)
    clean = name.strip()
    if clean == MAIN_KEY:
        raise ValueError(tr('اسم محجوز.'))
    color = color_hex or suggest_new_profile_color()           # before it exists: it counts no theme yet
    path = engine.create_profile(clean)
    get_profile_badge(clean)                                    # its number, kept for its order
    set_profile_color(clean, color)
    join_warmup(clean)
    return path


def join_warmup(key: str) -> bool:
    """A new account joins the warm-up the moment it exists. "All isolated accounts" ("*") covers it
    already; a list of picked accounts does not, so the new one is added to it. A fresh per-account
    state means auto mode tries it on its very next minute. Returns True when the list changed."""
    changed = False

    def _apply(meta: dict) -> None:
        nonlocal changed
        warm = _warmup_prefs(meta)
        if warm is not None:
            picked = [a for a in warm.get("accounts") or [] if isinstance(a, str)]
            if "*" not in picked and "all" not in picked and key not in picked:
                warm["accounts"] = picked + [key]
                changed = True
        auto = _warmup_auto_state(meta)
        if auto is not None:
            auto.pop(key, None)              # a name used before must not inherit an old hold

    _mutate_studio_meta(_apply)
    return changed


def normalize_callback_url(raw_url: str) -> str:
    """Accept claude:// callbacks and convert https://claude.ai/magic-link... into claude://."""
    url = raw_url.strip()
    if not url:
        raise ValueError(tr('الرابط فارغ.'))
    if any(ch.isspace() for ch in url):
        raise ValueError(tr('الرابط يحتوي على مسافات غير صالحة.'))

    parsed = urllib.parse.urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme == "claude":
        return url
    if scheme in ("http", "https") and parsed.netloc.lower() == "claude.ai" and parsed.path.startswith("/magic-link"):
        return urllib.parse.urlunsplit(("claude", "claude.ai", parsed.path, parsed.query, parsed.fragment))
    raise ValueError(tr('الرابط يجب أن يبدأ بـ claude:// أو https://claude.ai/magic-link'))


def launch_with_callback(name: str, callback_url: str) -> None:
    """Pass a claude:// (or converted magic-link) callback directly to an isolated profile window."""
    engine.set_app(engine.CLAUDE, persist=False)
    url = normalize_callback_url(callback_url)

    exe = engine.find_app_exe(app=engine.CLAUDE)
    if exe is None:
        raise engine.AppNotFound(engine.CLAUDE)
    data_dir = engine._profile_path(name)
    data_dir.mkdir(parents=True, exist_ok=True)
    env = engine.profile_env(name)
    engine.spawn_app([str(exe), f"--user-data-dir={data_dir}", "--", url], env)   # its own program, not our child


def _pid_alive(pid: int) -> bool:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _account_pids(key: str) -> list[int]:
    return engine.default_slot_pids(engine.CLAUDE) if key == MAIN_KEY else engine.running_profiles().get(key, [])


_WM_QUERYENDSESSION, _WM_ENDSESSION, _ENDSESSION_CLOSEAPP = 0x0011, 0x0016, 0x1
_SMTO_ABORTIFHUNG = 0x0002
END_SESSION_WAIT = 6.0           # Claude quits in about half a second; past this, the old way


def _windows_of_pids(pids: set[int]) -> list[int]:
    """Every top-level window (shown or hidden) of these processes."""
    from ctypes import wintypes

    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found: list[int] = []

    def visit(hwnd, _lparam):
        pid = wintypes.DWORD()
        _USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            found.append(hwnd)
        return True

    _USER32.EnumWindows(proc(visit), 0)
    return found


def _send_message(hwnd: int, msg: int, wparam: int, lparam: int, timeout_ms: int) -> None:
    from ctypes import wintypes

    result = ctypes.c_size_t()
    _USER32.SendMessageTimeoutW(wintypes.HWND(hwnd), msg, wparam, lparam, _SMTO_ABORTIFHUNG, timeout_ms,
                                ctypes.byref(result))


def end_session_close(pids: list[int], *, wait: float = END_SESSION_WAIT) -> bool:
    """Ask Claude to quit the way Windows does when it signs out (WM_QUERYENDSESSION, then
    WM_ENDSESSION with ENDSESSION_CLOSEAPP, as the Restart Manager sends). Chromium then writes its
    cookies and settings to disk and exits by itself, in about half a second; a forced end gives it
    no chance to save a cookie it renewed in the last half minute (it keeps those in memory between
    writes), the one way a close could sign an account out. True when every process is gone."""
    alive = {p for p in pids if _pid_alive(p)}
    if not alive:
        return True
    windows = _windows_of_pids(alive)
    for hwnd in windows:
        _send_message(hwnd, _WM_QUERYENDSESSION, 0, _ENDSESSION_CLOSEAPP, 2000)
    for hwnd in windows:
        _send_message(hwnd, _WM_ENDSESSION, 1, _ENDSESSION_CLOSEAPP, 3000)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if not any(_pid_alive(p) for p in alive):
            return True
        time.sleep(0.2)
    return not any(_pid_alive(p) for p in alive)


def close_account(key: str, *, grace: float = 4.0) -> int:
    """Close the account's Claude the way that keeps its sign-in: first the sign-out request
    Claude answers by saving and quitting (end_session_close); only when it has not quit after
    that, WM_CLOSE, `grace` s, a wait for its sign-in files to settle, and then force.
    Returns how many processes were running.
    """
    engine.set_app(engine.CLAUDE, persist=False)
    pids = _account_pids(key)
    if not pids:
        return 0
    if end_session_close(pids):
        return len(pids)
    for hwnd in find_profile_windows().get(key, []):
        _USER32.PostMessageW(hwnd, 0x0010, 0, 0)               # WM_CLOSE
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and any(_pid_alive(p) for p in pids):
        time.sleep(0.2)
    left = [p for p in pids if _pid_alive(p)]
    if left:
        # Claude's X only hides it to the tray, so the force step is the usual end. Never
        # cut it off in the middle of saving its sign-in (config.json token cache, cookies).
        _wait_until_sign_in_saved(_account_userdata_dir(key))
        engine._kill_pids([p for p in left if _pid_alive(p)])
    return len(pids)


def close_isolated_accounts() -> list[str]:
    """Close every open isolated account the safe way (close_account each); the main account is
    never touched. Used before deleting the accounts folder, so no profile is cut off mid-write."""
    engine.set_app(engine.CLAUDE, persist=False)
    closed = []
    for key, pids in engine.running_profiles().items():
        if key == MAIN_KEY or not pids:
            continue
        try:
            close_account(key)
            closed.append(key)
        except Exception:                     # one stubborn window must not stop the others
            pass
    return closed


def _account_userdata_dir(key: str) -> Path | None:
    if key == MAIN_KEY:
        return engine.default_slot_dir(engine.CLAUDE)
    prof = engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname / key
    return engine.claude_profile_userdata(prof) if prof.is_dir() else None


def _wait_until_sign_in_saved(userdata_dir: Path | None, *, quiet: float = 1.5, limit: float = 8.0) -> bool:
    """Wait (up to `limit` s) until the sign-in files have been still for `quiet` s and no
    cookie write is open. True when they settled, False when the limit ran out."""
    if userdata_dir is None:
        return True
    watched = (userdata_dir / "config.json", userdata_dir / "Network" / "Cookies")
    journal = userdata_dir / "Network" / "Cookies-journal"
    deadline = time.monotonic() + limit
    while True:
        now = time.time()
        busy = journal.exists()
        for f in watched:
            try:
                busy = busy or (now - f.stat().st_mtime) < quiet
            except OSError:
                pass
        if not busy:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


def _rekey_account_links(old: str, new: str) -> None:
    """A renamed account keeps its plan, its work modes and the projects bound to it."""
    def _apply(meta: dict) -> None:
        plans = meta.get("plans")
        if isinstance(plans, dict) and old in plans:
            plans[new] = plans.pop(old)
        modes = meta.get("work_modes")
        if isinstance(modes, dict):
            for name, keys in modes.items():
                if isinstance(keys, list):
                    modes[name] = [new if k == old else k for k in keys]
        bound = meta.get("project_accounts")
        if isinstance(bound, dict):
            for path, key in list(bound.items()):
                if key == old:
                    bound[path] = new
        warm = _warmup_prefs(meta)
        if warm is not None:
            warm["accounts"] = [new if k == old else k for k in warm.get("accounts") or [] if isinstance(k, str)]
            times = warm.get("times")
            if isinstance(times, dict) and old in times:
                times[new] = times.pop(old)
        auto = _warmup_auto_state(meta)
        if auto is not None and old in auto:
            auto[new] = auto.pop(old)

    _mutate_studio_meta(_apply)


def _warmup_prefs(meta: dict) -> dict | None:
    """The saved warm-up schedule (prefs "warmup") inside studio meta, when there is one."""
    prefs = meta.get("prefs")
    warm = prefs.get("warmup") if isinstance(prefs, dict) else None
    return warm if isinstance(warm, dict) else None


def _warmup_auto_state(meta: dict) -> dict | None:
    """The warm-up auto mode's per-account state (prefs "warmup_auto"), when there is one."""
    prefs = meta.get("prefs")
    auto = prefs.get("warmup_auto") if isinstance(prefs, dict) else None
    return auto if isinstance(auto, dict) else None


def safe_rename_profile(old: str, new: str) -> None:
    if old == MAIN_KEY or new == MAIN_KEY:
        raise ValueError(tr('لا يمكن إعادة تسمية الحساب الرئيسي.'))
    engine.set_app(engine.CLAUDE, persist=False)
    if engine.running_profiles().get(old):
        raise RuntimeError(tr('أغلق نافذة هذا الحساب أولاً قبل إعادة تسميته.'))
    color = get_profile_color(old)
    note = get_profile_note(old)
    if note:
        set_profile_note(new, note)
    alias = get_profile_alias(old)
    badge = get_profile_badge(old)
    engine.rename_profile(old, new)
    _rekey_account_links(old, new)
    picture = profile_picture(old)
    if picture:
        try:
            picture.replace(profile_picture_path(new))
        except OSError:
            pass
    _cleanup_profile_meta(old)
    remove_profile_shortcut(old)
    _set_profile_badge(new, badge)
    set_profile_color(new, color)
    if alias:
        set_profile_alias(new, alias)


REMOVED_ACCOUNTS = "removed_accounts"   # studio meta: deleted accounts whose Claude Code tokens still count


def removed_accounts() -> dict:
    """{key: {"name", "sessions": [cliSessionId, ...], "at"}} of accounts deleted here, for the token table."""
    data = load_studio_meta().get(REMOVED_ACCOUNTS)
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _remember_removed_account(name: str) -> None:
    """Before an account's folder is deleted: the Claude Code sessions it started. Their transcripts
    stay in ~/.claude/projects, but the list that says whose they are lives in that folder, so without
    this the account's tokens would fall to "terminal, no account". Session ids and the name only."""
    import token_usage                      # imported here: token_usage imports this module

    sessions = list_code_sessions(include_archived=True)
    mine = {cli for cli, key in token_usage.owners(sessions).items() if key == name}
    if not mine:
        return
    shown = next((s.source_name for s in sessions if s.source_key == name), name)

    def _apply(meta: dict) -> None:
        bucket = meta.get(REMOVED_ACCOUNTS) if isinstance(meta.get(REMOVED_ACCOUNTS), dict) else {}
        old = bucket.get(name) if isinstance(bucket.get(name), dict) else {}
        before = {x for x in old.get("sessions") or [] if isinstance(x, str)}
        bucket[name] = {"name": shown, "sessions": sorted(before | mine),
                        "at": datetime.now().isoformat(timespec="seconds")}
        meta[REMOVED_ACCOUNTS] = bucket

    _mutate_studio_meta(_apply)


def safe_delete_profile(name: str) -> None:
    if name == MAIN_KEY:
        raise ValueError(tr('محمي: لا يمكن حذف الحساب الرئيسي أبداً.'))
    engine.set_app(engine.CLAUDE, persist=False)
    if engine.running_profiles().get(name):
        raise RuntimeError(tr('الحساب مفتوح حالياً. أغلقه أولاً قبل الحذف.'))
    _remember_removed_account(name)         # its tokens keep counting under its name
    engine.delete_profile(name)
    _cleanup_profile_meta(name)
    remove_profile_shortcut(name)
    profile_picture_path(name).unlink(missing_ok=True)


# --- Code Session Relay (add-only, zero token touch) ---------------------- #
def _session_org_dirs(userdata_dir: Path | None) -> list[tuple[str, str, Path]]:
    if userdata_dir is None:
        return []
    base = userdata_dir / "claude-code-sessions"
    if not base.is_dir():
        return []
    dirs: list[tuple[str, str, Path]] = []
    for acct in base.iterdir():
        if not acct.is_dir():
            continue
        for org in acct.iterdir():
            if org.is_dir():
                dirs.append((acct.name, org.name, org))
    return dirs


def format_session_timestamp(raw: object) -> tuple[str, float]:
    """Convert epoch-ms integers or ISO strings to (display_text, sort_epoch_seconds)."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
        secs = float(raw) / 1000.0 if raw > 1e11 else float(raw)
        try:
            dt = datetime.fromtimestamp(secs)
            return dt.strftime("%Y-%m-%d %H:%M"), secs
        except (OSError, OverflowError, ValueError):
            return str(raw), 0.0
    if isinstance(raw, str) and raw.strip():
        txt = raw.strip()
        if txt.isdigit():
            return format_session_timestamp(int(txt))
        try:
            dt = datetime.fromisoformat(txt.replace("Z", "+00:00")).astimezone()
            return dt.strftime("%Y-%m-%d %H:%M"), dt.timestamp()
        except ValueError:
            return txt[:19].replace("T", " "), 0.0
    return "—", 0.0


_RE_SYS_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL | re.IGNORECASE)
_RE_TOOLS_BEFORE = re.compile(r"<tools-used-before-summary>.*?</tools-used-before-summary>", re.DOTALL | re.IGNORECASE)
_RE_TRANSCRIPT_PTR = re.compile(
    r"If you need specific details from before compaction[^\n]*\n?"
    r"(?:Continue the conversation from where it left off[^\n]*\n?)?"
    r"(?:The messages after this summary are the most recent messages[^\n]*\n?)?",
    re.IGNORECASE,
)


def _encode_cwd_dir_name(cwd: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def find_cli_jsonl_path(cli_session_id: str, cwd: str = "") -> Path | None:
    """Locate the local Claude Code CLI transcript (.jsonl) for a session ID."""
    if not cli_session_id or not _PROJECTS_ROOT.is_dir():
        return None
    filename = f"{cli_session_id}.jsonl"
    if cwd:
        direct = _PROJECTS_ROOT / _encode_cwd_dir_name(cwd) / filename
        if direct.is_file():
            return direct
    try:
        for proj_dir in _PROJECTS_ROOT.iterdir():
            if not proj_dir.is_dir():
                continue
            cand = proj_dir / filename
            if cand.is_file():
                return cand
    except OSError:
        pass
    return None


def inspect_cli_session_metrics(cli_session_id: str, cwd: str = "") -> tuple[int, int, Path | None]:
    """Return (raw_bytes, active_context_tokens, jsonl_path) by scanning backwards in chunks."""
    jsonl_path = find_cli_jsonl_path(cli_session_id, cwd)
    if jsonl_path is None:
        return 0, 0, None
    try:
        size = jsonl_path.stat().st_size
        with jsonl_path.open("rb") as f:
            end = size
            step = 262144  # 256 KB window; scan back up to 2 MB for the latest usage record
            max_scan = 2097152
            scanned = 0
            while end > 0 and scanned < max_scan:
                start = max(0, end - step)
                f.seek(start)
                chunk = f.read(end - start).decode("utf-8", "replace")
                scanned += end - start
                end = start
                lines = chunk.splitlines()[1:] if start > 0 else chunk.splitlines()
                for ln in reversed(lines):
                    if '"usage"' not in ln:
                        continue
                    try:
                        rec = json.loads(ln)
                    except ValueError:
                        continue
                    msg = rec.get("message")
                    if not isinstance(msg, dict):
                        continue
                    u = msg.get("usage")
                    if isinstance(u, dict):
                        tokens = (
                            int(u.get("input_tokens") or 0)
                            + int(u.get("cache_creation_input_tokens") or 0)
                            + int(u.get("cache_read_input_tokens") or 0)
                        )
                        if tokens > 0:
                            return size, tokens, jsonl_path
    except OSError:
        return 0, 0, jsonl_path
    return size, 0, jsonl_path


def _clean_compact_summary(text: str) -> str:
    cleaned = _RE_SYS_REMINDER.sub("", text)
    cleaned = _RE_TOOLS_BEFORE.sub("", cleaned)
    cleaned = _RE_TRANSCRIPT_PTR.sub("", cleaned)
    lines = [ln.rstrip() for ln in cleaned.splitlines()]
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    prefix = "This session is being continued from a previous conversation that ran out of context."
    if out.startswith(prefix):
        out = out[len(prefix):].lstrip(" \n:")
    return out


_RE_SUMMARY_SECTION = re.compile(r"(?m)^[ \t]*\d+\.[ \t]+[A-Z][^\n:]{2,60}:")
_TRIM_NOTE = "\n... [trimmed] ...\n"
# What a continuation needs most: what was asked, what is left, where it stopped, what is next.
_KEEP_WHOLE_SECTIONS = ("Primary Request", "Pending Tasks", "Current Work", "Optional Next Step")


def _trim_compact_summary(text: str, limit: int) -> str:
    """Fit a compact summary into `limit` chars without dropping its tail.

    The summary's last sections (Pending Tasks, Current Work, Next Step) are what the new
    session needs most, so instead of cutting the end off, the longest middle sections
    (code excerpts, errors, quoted messages) are shortened first.
    """
    if len(text) <= limit:
        return text
    marks = [m.start() for m in _RE_SUMMARY_SECTION.finditer(text)]
    if len(marks) < 2:
        head = int(limit * 0.4)
        return text[:head].rstrip() + _TRIM_NOTE + text[-(limit - head):].lstrip()
    parts = [text[: marks[0]]] + [text[a:b] for a, b in zip(marks, marks[1:] + [len(text)])]
    keep = [any(k in p[:80] for k in _KEEP_WHOLE_SECTIONS) for p in parts]
    keep[0] = True
    note = _TRIM_NOTE
    while sum(len(p) for p in parts) > limit:
        idx = max((i for i, k in enumerate(keep) if not k), key=lambda i: len(parts[i]), default=None)
        if idx is None or len(parts[idx]) <= 400:
            break
        excess = sum(len(p) for p in parts) - limit
        target = max(400, len(parts[idx]) - excess - len(note))
        parts[idx] = parts[idx][:target].rstrip() + note
        keep[idx] = True if target <= 400 else keep[idx]
    out = "".join(parts)
    if len(out) > limit:              # the kept sections alone are too long: keep both ends
        head = int(limit * 0.4)
        out = out[:head].rstrip() + note + out[-(limit - head):].lstrip()
    return out


def _is_synthetic_reply(rec: dict) -> bool:
    """Claude Code's own notices (limit reached, API errors) stored as assistant messages."""
    msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    return bool(rec.get("isApiErrorMessage")) or msg.get("model") == "<synthetic>"


_EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def _edited_files(content: object) -> list[str]:
    if not isinstance(content, list):
        return []
    out: list[str] = []
    for blk in content:
        if isinstance(blk, dict) and blk.get("type") == "tool_use" and blk.get("name") in _EDIT_TOOLS:
            inp = blk.get("input") if isinstance(blk.get("input"), dict) else {}
            path = inp.get("file_path") or inp.get("notebook_path")
            if isinstance(path, str) and path:
                out.append(path)
    return out


def _extract_text_blocks(content: object) -> str:
    if isinstance(content, str):
        txt = content.strip()
        if txt.startswith("<task-notification>") or txt.startswith("<system-reminder>") or txt.startswith("<local-command"):
            return ""
        return txt
    if isinstance(content, list):
        parts: list[str] = []
        for blk in content:
            if not isinstance(blk, dict) or blk.get("type") != "text":
                continue
            t = str(blk.get("text") or "").strip()
            if not t or t.startswith("<task-notification>") or t.startswith("<system-reminder>"):
                continue
            parts.append(t)
        return "\n\n".join(parts).strip()
    return ""


RELAY_DETAILS = ("light", "balanced", "full")
DEFAULT_RELAY_DETAIL = "balanced"

# per level: (compact-summary chars, user-request chars, chars per request, interim replies,
#             chars per interim reply, final reply chars, edited files)
_DETAIL_LIMITS = {
    "light": (16000, 4000, 600, 4, 260, 12000, 25),
    "balanced": (30000, 12000, 900, 8, 700, 16000, 60),
    "full": (60000, 30000, 2000, 16, 1600, 24000, 150),
}

_TODO_TOOLS = ("TodoWrite",)


def _task_list(content: object) -> list[tuple[str, str]] | None:
    """[(status, text)] from the newest TodoWrite / update_plan call in `content`, else None."""
    if not isinstance(content, list):
        return None
    found = None
    for blk in content:
        if not (isinstance(blk, dict) and blk.get("type") == "tool_use"):
            continue
        name = str(blk.get("name") or "")
        inp = blk.get("input") if isinstance(blk.get("input"), dict) else {}
        items = None
        if name in _TODO_TOOLS:
            items = inp.get("todos")
        elif name.endswith("update_plan") and isinstance(inp.get("items"), list):
            items = inp.get("items")
        if isinstance(items, list):
            found = [
                (str(it.get("status") or "pending"), str(it.get("content") or it.get("activeForm") or "").strip())
                for it in items if isinstance(it, dict)
            ]
    return found


def _fit_requests(prompts: list[str], budget: int, per_item: int) -> str:
    """Every user request, each clipped; when over budget keep the first (the original intent)
    and as many of the newest as fit."""
    items = [p if len(p) <= per_item else p[:per_item].rstrip() + " …" for p in prompts]
    if not items:
        return ""
    joined = "\n---\n".join(items)
    if len(joined) <= budget:
        return joined
    first, rest = items[0], items[1:]
    kept: list[str] = []
    used = len(first) + 40
    for item in reversed(rest):
        if used + len(item) + 5 > budget:
            break
        kept.insert(0, item)
        used += len(item) + 5
    skipped = len(rest) - len(kept)
    middle = [f"… ({skipped} earlier requests omitted) …"] if skipped else []
    return "\n---\n".join([first] + middle + kept)


def session_has_compact_summary(jsonl_path: Path | None) -> bool:
    """True when Claude Code has written its own compact summary into the transcript."""
    if jsonl_path is None:
        return False
    try:
        with jsonl_path.open("rb") as f:
            for line in f:
                if b'"isCompactSummary":true' in line or b'"isCompactSummary": true' in line:
                    return True
    except OSError:
        return False
    return False


def extract_distilled_transcript(
    jsonl_path: Path,
    *,
    detail: str = DEFAULT_RELAY_DETAIL,
    max_summary_chars: int | None = None,
    max_user_chars: int | None = None,
    max_report_chars: int | None = None,
) -> dict[str, object]:
    """Distill a potentially huge Code JSONL transcript into a compact context seed + final reply.

    The seed carries: Claude's own compact summary (when the session was compacted), the user's
    requests since then, the latest task list, every file edited since then, recent progress notes,
    and a resume instruction. The code itself is on disk, so the new session reads files as they
    really are instead of trusting a copy in the summary.
    """
    lim = _DETAIL_LIMITS.get(detail, _DETAIL_LIMITS[DEFAULT_RELAY_DETAIL])
    sum_chars = max_summary_chars or lim[0]
    user_chars = max_user_chars or lim[1]
    per_request, n_interim, interim_chars = lim[2], lim[3], lim[4]
    report_chars = max_report_chars or lim[5]
    max_files = lim[6]

    records: list[dict] = []
    with jsonl_path.open("r", encoding="utf-8", errors="replace") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if isinstance(rec, dict):
                records.append(rec)

    start_idx = 0
    for idx, rec in enumerate(records):
        if rec.get("type") == "system" and rec.get("subtype") == "compact_boundary":
            start_idx = idx

    compact_summary = ""
    human_prompts: list[str] = []
    assistant_texts: list[str] = []
    edited: list[str] = []
    tasks: list[tuple[str, str]] | None = None
    last_prompt = ""
    cwd = ""
    version = "2.1.334"
    git_branch = "HEAD"
    total_user_turns = 0

    for rec in records:
        if rec.get("type") == "last-prompt" and isinstance(rec.get("lastPrompt"), str):
            last_prompt = rec["lastPrompt"].strip()
        if not cwd and isinstance(rec.get("cwd"), str):
            cwd = rec["cwd"]
        if isinstance(rec.get("version"), str) and rec["version"]:
            version = rec["version"]
        if isinstance(rec.get("gitBranch"), str) and rec["gitBranch"]:
            git_branch = rec["gitBranch"]
        if rec.get("type") == "user" and not rec.get("isMeta") and not rec.get("isCompactSummary"):
            if _extract_text_blocks((rec.get("message") or {}).get("content")):
                total_user_turns += 1
        if rec.get("type") == "assistant" and not _is_synthetic_reply(rec):
            newest = _task_list((rec.get("message") or {}).get("content"))
            if newest is not None:
                tasks = newest            # the task list survives a compaction: read the whole file

    for rec in records[start_idx:]:
        if rec.get("isCompactSummary") is True:
            raw_sum = _extract_text_blocks((rec.get("message") or {}).get("content"))
            if raw_sum:
                compact_summary = _clean_compact_summary(raw_sum)
            continue
        rtype = rec.get("type")
        if rtype == "user" and not rec.get("isMeta"):
            txt = _extract_text_blocks((rec.get("message") or {}).get("content"))
            if txt:
                human_prompts.append(txt)
        elif rtype == "assistant" and not _is_synthetic_reply(rec):
            content = (rec.get("message") or {}).get("content")
            edited.extend(_edited_files(content))
            txt = _extract_text_blocks(content)
            if txt:
                assistant_texts.append(txt)

    compact_summary = _trim_compact_summary(compact_summary, sum_chars)

    seed_sections = [
        "[Session moved from another account by Cladx Switcher — compact hand-over of the previous conversation]\n"
        "Everything needed from the earlier conversation is summarized below. Do not read the original .jsonl transcript."
    ]
    if compact_summary:
        seed_sections.append("## Summary of the conversation so far\n" + compact_summary)
    if human_prompts:
        title = "## User requests since that summary" if compact_summary else "## User requests in this session"
        seed_sections.append(f"{title}\n{_fit_requests(human_prompts, user_chars, per_request)}")
    elif last_prompt:
        seed_sections.append(f"## Latest user request\n{last_prompt[:user_chars]}")

    if tasks:
        marks = {"completed": "[x]", "in_progress": "[>]"}
        lines = "\n".join(f"- {marks.get(st, '[ ]')} {txt}" for st, txt in tasks if txt)
        seed_sections.append(f"## Task list (latest state)\n{lines}")

    if edited:
        recent = list(dict.fromkeys(reversed(edited)))[:max_files]      # newest first, unique
        seed_sections.append("## Files edited (newest first)\n" + "\n".join(f"- {p}" for p in recent))

    if len(assistant_texts) > 1:
        interim = [t for t in assistant_texts[:-1] if len(t) >= 40][-n_interim:]
        if interim:
            bullets = "\n".join(
                f"- {t[:interim_chars].replace(chr(10), ' ')}{' …' if len(t) > interim_chars else ''}" for t in interim)
            seed_sections.append(f"## Progress notes before the last reply\n{bullets}")

    seed_sections.append(
        "## How to resume\n"
        "Continue the same work from where it stopped. The files listed above are current on disk: read the "
        "ones you need before changing them instead of relying on this summary for exact code. Keep the user's "
        "language and any rules they set earlier."
    )

    final_assistant = assistant_texts[-1] if assistant_texts else ""
    if len(final_assistant) > report_chars:
        final_assistant = final_assistant[-report_chars:]

    seed_user_text = "\n\n".join(s for s in seed_sections if s).strip()
    est_tokens = estimate_relay_tokens(seed_user_text, final_assistant)
    return {
        "seed_user_text": seed_user_text,
        "final_assistant_text": final_assistant,
        "last_prompt": last_prompt or (human_prompts[-1] if human_prompts else seed_user_text[:300]),
        "cwd": cwd,
        "version": version,
        "git_branch": git_branch,
        "distilled_est_tokens": est_tokens,
        "has_compact_summary": bool(compact_summary),
        "user_turns": total_user_turns,
        "detail": detail if detail in _DETAIL_LIMITS else DEFAULT_RELAY_DETAIL,
    }


class _EntryFields(NamedTuple):
    """What list_code_sessions takes from one session entry file: a few short values, not the file."""

    archived: bool
    cli: str
    title: str
    cwd: str
    activity: object                 # lastActivityAt, as the file has it
    compact: bool
    est_tokens: object
    focused: float = 0.0             # lastFocusedAt (ms)


# The entries are read on every look at the sessions (each account read, and the menus), and one is
# about 90 KB of JSON for these few values: {file: ((mtime_ns, size), fields)} keeps them, so only a file
# that changed is read again. Each listing builds a new dict of the files it saw and puts it here whole:
# files that went away drop out, and listings on several threads never see each other's half.
_entry_fields: dict[str, tuple[tuple[int, int], _EntryFields]] = {}
_ENTRY_SETTLED_NS = 2_000_000_000    # younger files are not kept: a second write can carry the same time and size


def _read_entry_fields(path: Path) -> _EntryFields | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    focused = data.get("lastFocusedAt")
    return _EntryFields(
        archived=data.get("isArchived") is True,
        cli=str(data.get("cliSessionId") or ""),
        title=str(data.get("title") or data.get("customTitle") or path.stem),
        cwd=str(data.get("cwd") or data.get("projectPath") or ""),
        activity=data.get("lastActivityAt") or data.get("createdAt"),
        compact=bool(data.get("compactSourceCliId")),
        est_tokens=data.get("distilledEstTokens"),
        focused=float(focused) if isinstance(focused, (int, float)) else 0.0)


def _entry_fields_of(path: Path, keep: dict) -> _EntryFields | None:
    """The fields of one entry, from the last listing when the file is the same since; put in `keep`
    for the next one. None when it cannot be read."""
    try:
        st = path.stat()                     # before the read: a write in between shows as a change next time
    except OSError:
        return None
    stamp, known = (st.st_mtime_ns, st.st_size), _entry_fields.get(str(path))
    fields = known[1] if known is not None and known[0] == stamp else _read_entry_fields(path)
    if fields is not None and time.time_ns() - st.st_mtime_ns > _ENTRY_SETTLED_NS:
        keep[str(path)] = (stamp, fields)
    return fields


def list_code_sessions(*, include_archived: bool = False, include_metrics: bool = False) -> list[CodeSessionEntry]:
    """List local Claude Code tab sessions across Main and all isolated profiles. The entries are new
    objects on every call: a caller may change its own."""
    global _entry_fields
    snapshots = list_account_snapshots(fetch_usage=False, use_disk_cache=False)
    relays = load_studio_meta().get("compact_relays", {})
    if not isinstance(relays, dict):
        relays = {}
    entries: list[CodeSessionEntry] = []
    keep: dict[str, tuple[tuple[int, int], _EntryFields]] = {}
    for snap in snapshots:
        for acct_uuid, org_uuid, org_dir in _session_org_dirs(snap.userdata_dir):
            for f in org_dir.glob("local_*.json"):
                fields = _entry_fields_of(f, keep)
                if fields is None or (fields.archived and not include_archived):
                    continue
                cli_id, title, cwd = fields.cli, fields.title, fields.cwd
                ts_text, ts_sort = format_session_timestamp(fields.activity)
                relay_info = relays.get(cli_id) if cli_id else None
                is_compact = (
                    fields.compact
                    or isinstance(relay_info, dict)
                    or title.endswith(" (خفيف)")
                )
                raw_bytes = 0
                raw_tokens = 0
                if include_metrics and cli_id:
                    raw_bytes, raw_tokens, _ = inspect_cli_session_metrics(cli_id, cwd)
                if raw_tokens == 0 and is_compact:
                    est = int(relay_info.get("est_tokens") or 0) if isinstance(relay_info, dict) else 0
                    raw_tokens = est or int(fields.est_tokens or 0) or (max(1, raw_bytes // 4) if raw_bytes else 0)
                entries.append(
                    CodeSessionEntry(
                        source_key=snap.key,
                        source_name=snap.display_name,
                        account_uuid=acct_uuid,
                        org_uuid=org_uuid,
                        filename=f.name,
                        file_path=f,
                        cli_session_id=cli_id,
                        title=title,
                        cwd=cwd,
                        last_activity=ts_text,
                        sort_ts=ts_sort,
                        raw_tokens=raw_tokens,
                        raw_bytes=raw_bytes,
                        is_compact=is_compact,
                        focused_at=fields.focused,
                    )
                )
    _entry_fields = keep
    entries.sort(key=lambda e: e.sort_ts, reverse=True)
    return entries


def _resolve_target_session_dir(session: CodeSessionEntry, target_key: str) -> tuple[str, str, Path]:
    if target_key == session.source_key:
        raise ValueError(tr('الحساب الهدف هو نفس الحساب المصدر.'))

    snapshots = {s.key: s for s in list_account_snapshots(fetch_usage=False, use_disk_cache=False)}
    target = snapshots.get(target_key)
    if target is None or target.userdata_dir is None:
        raise ValueError(tr('الحساب الهدف غير موجود.'))

    dest_dirs = _session_org_dirs(target.userdata_dir)
    cfg_path = target.userdata_dir / "config.json"
    if cfg_path.is_file():
        try:
            acct_id = str(json.loads(cfg_path.read_text(encoding="utf-8")).get("lastKnownAccountUuid") or "")
        except (OSError, ValueError):
            acct_id = ""
        if acct_id:
            matching = [d for d in dest_dirs if d[0] == acct_id]
            dest_dirs = matching

    if not dest_dirs:
        raise RuntimeError(
            tr('الحساب الهدف لم يفتح تبويب Code بعد. افتح تبويب Code فيه مرة واحدة أولاً ثم أعد المحاولة.')
        )
    return dest_dirs[0]


def estimate_relay_tokens(seed_text: str, final_text: str = "") -> int:
    """Rough token count of a relayed summary (same rule the distiller uses)."""
    return max(1, (len(seed_text) + len(final_text)) // 3)


def _existing_compact_relay(session: CodeSessionEntry, dest_org_dir: Path) -> tuple[Path, dict] | None:
    """A compacted copy of `session` that the target already has (unless the user deleted it)."""
    if not session.cli_session_id:
        return None
    relays = load_studio_meta().get("compact_relays", {})
    for item in dest_org_dir.glob("local_*.json"):
        try:
            existing = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(existing, dict):
            continue
        ex_cli = str(existing.get("cliSessionId") or "")
        ex_info = relays.get(ex_cli) if isinstance(relays, dict) else None
        if existing.get("compactSourceCliId") == session.cli_session_id or (
            isinstance(ex_info, dict) and ex_info.get("source_cli") == session.cli_session_id
        ):
            return item, existing
    return None


def _relay_copy_archived(dest_org_dir: Path, item: Path, data: dict) -> bool:
    """True when Claude hides this copy: archived in the session itself or in the folder's index."""
    if data.get("isArchived") is True:
        return True
    try:
        idx = json.loads((dest_org_dir / "archived-sessions.idx").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    archived = idx.get("archived") if isinstance(idx, dict) else None
    return isinstance(archived, list) and item.stem in archived


def relay_target_ready(snap: AccountSnapshot) -> bool:
    """True once the account has opened its Code tab (relayed sessions need its folder)."""
    try:
        return bool(_session_org_dirs(snap.userdata_dir))
    except Exception:
        return False


def prepare_compact_relay(session: CodeSessionEntry, detail: str = DEFAULT_RELAY_DETAIL) -> dict[str, object]:
    """The summary a compact relay would send, for review/editing before it is written anywhere."""
    _, raw_tokens, jsonl_path = inspect_cli_session_metrics(session.cli_session_id, session.cwd)
    if jsonl_path is None:
        raise RuntimeError(tr('لم يتم العثور على سجل المحادثة المحلي (.jsonl) لضغطه.'))
    distilled = extract_distilled_transcript(jsonl_path, detail=detail)
    distilled["raw_tokens"] = raw_tokens
    return distilled


def relay_code_session(session: CodeSessionEntry, target_key: str) -> str:
    """Copy a Code-tab session index file into target profile's own session folder.

    Strictly add-only: never touches Cookies, Local State, or config.json. Only the fallback
    when the target's Claude Desktop did not take the resume link (see deliver_session).
    """
    if target_key == MAIN_KEY:
        raise ValueError(tr('حماية: لا نكتب في الحساب الرئيسي.'))
    if not session_format.writable():
        return "format_changed"
    _, _, dest_org_dir = _resolve_target_session_dir(session, target_key)
    dest_file = dest_org_dir / session.filename
    if dest_file.exists():
        return "already_exists"

    sess_id = session.filename.removeprefix("local_").removesuffix(".json")
    for item in dest_org_dir.iterdir():
        if item.name.startswith("deleted_"):
            if (sess_id and sess_id in item.name) or (
                session.cli_session_id and session.cli_session_id in item.name
            ):
                return "skipped_deleted"
        elif item.name.startswith("local_") and item.name.endswith(".json") and session.cli_session_id:
            try:
                existing_cli = str(json.loads(item.read_text(encoding="utf-8")).get("cliSessionId") or "")
                if existing_cli == session.cli_session_id:
                    return "already_exists"
            except (OSError, ValueError):
                pass

    shutil.copy2(session.file_path, dest_file)

    def _log(meta: dict) -> None:
        log = meta.get("relay_log")
        if not isinstance(log, list):
            log = []
            meta["relay_log"] = log
        log.append({"title": session.title, "source_key": session.source_key, "target_key": target_key,
                    "ts": time.time(), "mode": "raw", "dest_file": str(dest_file),
                    "source_file": str(session.file_path), "raw_tokens": int(session.raw_tokens or 0)})
        del log[:-100]

    _mutate_studio_meta(_log)
    return "copied"


@claude_hold.guarded
def compact_relay_code_session(
    session: CodeSessionEntry,
    target_key: str,
    *,
    model_override: str | None = None,
    effort_override: str | None = None,
    title_suffix: str = " (خفيف)",
    distilled: dict | None = None,
    detail: str = DEFAULT_RELAY_DETAIL,
    force: bool = False,
    write_entry: bool = True,
) -> dict[str, object]:
    """Create a fresh ultra-lightweight distilled Code session for `target_key`.

    An earlier compact copy in the target makes this return status "already_exists" (with that
    copy's title and date) unless `force`, which writes a new, up-to-date copy beside it.

    Never modifies the source session, avoids replaying bloated tool_result history
    into the target account's prompt cache, and optionally tunes model/effort.
    `distilled` is a reviewed (possibly edited) result of `prepare_compact_relay`.

    `write_entry=False` writes only the conversation; open it with `open_session_in_account`
    and the target's Claude Desktop adds it to its own list (no restart, nothing written into
    that profile). "dest_file" is then the entry Desktop will create.
    """
    dest_acct, dest_org, dest_org_dir = _resolve_target_session_dir(session, target_key)

    existing = None if force else _existing_compact_relay(session, dest_org_dir)
    if existing is not None:
        item, data = existing
        created_text, created_ts = format_session_timestamp(data.get("createdAt"))
        return {
            "status": "already_exists",
            "dest_file": str(item),
            "cli": str(data.get("cliSessionId") or ""),
            "title": str(data.get("title") or session.title),
            "existing_created": created_text,
            # The source kept going after this copy was made: the copy is an old snapshot,
            # often under the source's old auto-title, so the user does not recognise it.
            "existing_stale": bool(created_ts and session.sort_ts and session.sort_ts > created_ts + 60),
            "existing_archived": _relay_copy_archived(dest_org_dir, item, data),
            "raw_tokens": session.raw_tokens,
            "distilled_est_tokens": 0,
        }

    raw_bytes, raw_tokens, jsonl_path = inspect_cli_session_metrics(session.cli_session_id, session.cwd)
    if jsonl_path is None:
        raise RuntimeError(tr('لم يتم العثور على سجل المحادثة المحلي (.jsonl) لضغطه.'))

    if distilled is None:
        distilled = extract_distilled_transcript(jsonl_path, detail=detail)
    else:
        distilled = dict(distilled)
        distilled["distilled_est_tokens"] = estimate_relay_tokens(
            str(distilled.get("seed_user_text") or ""), str(distilled.get("final_assistant_text") or ""))
    src_meta = json.loads(session.file_path.read_text(encoding="utf-8"))
    if not isinstance(src_meta, dict):
        raise RuntimeError(tr('ملف بيانات الجلسة المصدر غير صالح.'))

    new_cli_uuid = str(uuid.uuid4())
    # Without an entry, Desktop names it local_<cli> when it imports: a fallback entry matches that.
    new_local_uuid = str(uuid.uuid4()) if write_entry else new_cli_uuid
    u1_uuid = str(uuid.uuid4())
    a1_uuid = str(uuid.uuid4())
    now_ms = int(time.time() * 1000)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    orig_title = str(src_meta.get("title") or session.title or "Session")
    new_title = orig_title if orig_title.endswith(title_suffix) else f"{orig_title}{title_suffix}"
    own_model, own_effort = session_settings(session)          # its picker, else its last reply
    chosen_model = model_override or own_model or "claude-sonnet-5-5"
    chosen_effort = effort_override or own_effort or "medium"
    cwd = str(distilled["cwd"] or src_meta.get("cwd") or session.cwd)
    version = str(distilled["version"] or "2.1.334")
    git_branch = str(distilled["git_branch"] or "HEAD")

    base_fields = {
        "isSidechain": False,
        "userType": "external",
        "entrypoint": "claude-desktop",
        "cwd": cwd,
        "sessionId": new_cli_uuid,
        "version": version,
        "gitBranch": git_branch,
    }

    out_records: list[dict] = [
        {"type": "custom-title", "customTitle": new_title, "sessionId": new_cli_uuid},
        {"type": "agent-name", "agentName": new_title, "sessionId": new_cli_uuid},
        {
            "type": "session-owner",
            "accountUuid": dest_acct,
            "organizationUuid": dest_org,
            "sessionId": new_cli_uuid,
        },
        {
            **base_fields,
            "parentUuid": None,
            "promptId": str(uuid.uuid4()),
            "type": "user",
            "uuid": u1_uuid,
            "timestamp": now_iso,
            "permissionMode": str(src_meta.get("permissionMode") or "default"),
            "message": {"role": "user", "content": [{"type": "text", "text": distilled["seed_user_text"]}]},
        },
    ]

    final_asst_text = str(distilled["final_assistant_text"] or "")
    has_asst = bool(final_asst_text)
    if has_asst:
        out_records.append(
            {
                **base_fields,
                "parentUuid": u1_uuid,
                "type": "assistant",
                "uuid": a1_uuid,
                "timestamp": now_iso,
                "message": {
                    "id": f"msg_relay_{new_cli_uuid[:12]}",
                    "type": "message",
                    "role": "assistant",
                    "model": chosen_model,
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "content": [{"type": "text", "text": final_asst_text}],
                },
            }
        )

    out_records.append(
        {
            "type": "last-prompt",
            "lastPrompt": str(distilled["last_prompt"]),
            "leafUuid": a1_uuid if has_asst else u1_uuid,
            "sessionId": new_cli_uuid,
        }
    )

    new_jsonl_path = jsonl_path.parent / f"{new_cli_uuid}.jsonl"
    jsonl_payload = "\n".join(json.dumps(r, ensure_ascii=False) for r in out_records) + "\n"
    engine._write_atomic(new_jsonl_path, jsonl_payload.encode("utf-8"))

    new_meta = session_format.portable(src_meta)
    for stale_key in (
        "remoteMcpServersConfig",
        "promptAppendSnapshot",
        "toolSurfaceSnapshot",
        "cliMcpAppServerNames",
        "connectorKeyHolders",
        "bridgeSessionId",
        "bridgeSessionUrl",
        "bridgeEpoch",
    ):
        new_meta.pop(stale_key, None)

    new_meta.update(
        {
            "sessionId": f"local_{new_local_uuid}",
            "cliSessionId": new_cli_uuid,
            "title": new_title,
            "model": chosen_model,
            "effort": chosen_effort,
            "createdAt": now_ms,
            "lastActivityAt": now_ms,
            "lastFocusedAt": now_ms,
            "lastTurnEdgeAt": now_ms,
            "completedTurns": 1 if has_asst else 0,
            "isArchived": False,
            "bridgeSessionIds": [],
            "remoteControlAutoEligible": True,
            "steeredByRemoteClient": False,
            "compactSourceCliId": session.cli_session_id,
            "distilledEstTokens": int(distilled["distilled_est_tokens"]),
        }
    )
    if has_asst:
        new_meta["lastAssistantUuid"] = a1_uuid
        new_meta["lastAssistantCliSessionId"] = new_cli_uuid
        if "postTurnSummaryFor" in new_meta:
            new_meta["postTurnSummaryFor"] = a1_uuid
    else:
        new_meta.pop("lastAssistantUuid", None)
        new_meta.pop("lastAssistantCliSessionId", None)
        new_meta.pop("postTurnSummary", None)
        new_meta.pop("postTurnSummaryFor", None)
        new_meta.pop("turnWrapUp", None)

    dest_file = dest_org_dir / f"local_{new_local_uuid}.json"
    if write_entry:
        session_format.require()
        engine._write_atomic(dest_file, json.dumps(new_meta, ensure_ascii=False, indent=2).encode("utf-8"))

    def _record_relay(meta: dict) -> None:
        relays = meta.get("compact_relays")
        if not isinstance(relays, dict):
            relays = {}
            meta["compact_relays"] = relays
        relays[new_cli_uuid] = {
            "source_cli": session.cli_session_id,
            "est_tokens": int(distilled["distilled_est_tokens"]),
            "raw_tokens": int(raw_tokens or 0),
            "title": new_title,
            "source_key": session.source_key,
            "source_file": str(session.file_path),
            "target_key": target_key,
            "ts": time.time(),
            "mode": "compact",
            "detail": str(distilled.get("detail") or detail),
            "dest_file": str(dest_file),
            "cli_jsonl": str(new_jsonl_path),
        }

    _mutate_studio_meta(_record_relay)

    return {
        "status": "copied",
        "dest_file": str(dest_file),
        "cli": new_cli_uuid,
        "cli_jsonl": str(new_jsonl_path),
        **({} if write_entry else {"entry": new_meta}),      # for write_relay_entry, if the link is not taken
        "title": new_title,
        "raw_bytes": raw_bytes,
        "raw_tokens": raw_tokens,
        "distilled_est_tokens": int(distilled["distilled_est_tokens"]),
        "model": chosen_model,
        "effort": chosen_effort,
    }


def relay_history() -> list[dict]:
    """Every move the studio made, newest first: compact relays and full copies."""
    meta = load_studio_meta()
    out: list[dict] = []
    relays = meta.get("compact_relays")
    if isinstance(relays, dict):
        for cli, info in relays.items():
            if isinstance(info, dict) and info.get("ts"):
                out.append({**info, "cli": cli})
    log = meta.get("relay_log")
    if isinstance(log, list):
        out.extend(dict(x) for x in log if isinstance(x, dict))
    for entry in out:
        archived = bool(entry.get("archived_source"))
        if entry.get("mode") == "resume":        # the same conversation went on there: no copy to remove
            entry["exists"], entry["undoable"] = True, archived
            continue
        entry["exists"] = bool(entry.get("dest_file")) and Path(str(entry["dest_file"])).is_file()
        entry["undoable"] = entry["exists"] or archived
    out.sort(key=lambda e: float(e.get("ts") or 0), reverse=True)
    return out


def undo_relay(entry: dict) -> bool:
    """Remove a moved copy the studio created (never the original session), and bring the
    original back from the archive if the move archived it. A "resume" move made no copy:
    undoing it only brings the original back, and the move stays in the history."""
    if entry.get("archived_source") and all(r.get("file") != entry.get("source_file") for r in pending_archives()):
        session_format.require()              # nothing half undone while Claude's files are left alone
    resume = entry.get("mode") == "resume"
    removed = False if resume else _remove_copy_files(entry)
    if entry.get("archived_source") and entry.get("source_file"):
        source = Path(str(entry["source_file"]))
        if source.is_file() and source.suffix == ".json":
            try:
                set_session_archived(source, False)
                removed = True
            except (OSError, ValueError):
                pass

    def _same(x: object) -> bool:
        return isinstance(x, dict) and x.get("dest_file") == entry.get("dest_file") and x.get("ts") == entry.get("ts")

    def _apply(meta: dict) -> None:
        relays = meta.get("compact_relays")
        if not resume and isinstance(relays, dict) and entry.get("cli") in relays:
            relays.pop(entry["cli"], None)
        log = meta.get("relay_log")
        if isinstance(log, list):
            if resume:
                for x in log:
                    if _same(x):
                        x.pop("archived_source", None)
            else:
                meta["relay_log"] = [x for x in log if not _same(x)]

    _mutate_studio_meta(_apply)
    return removed


def _remove_copy_files(entry: dict) -> bool:
    """Delete a moved copy's list entry and transcript (only .json/.jsonl, never anything else)."""
    removed = False
    for key in ("dest_file", "cli_jsonl"):
        raw = entry.get(key)
        path = Path(str(raw)) if raw else None
        if path is not None and path.is_file() and path.suffix in (".json", ".jsonl"):
            try:
                path.unlink()
                removed = True
            except OSError:
                pass
    return removed


def remove_copy_later(entry: dict) -> Callable[[], bool]:
    """The write for restart_account's `between` after undo_relay: a window that has the copy open
    keeps it in memory and writes its entry back (when it fails to resume it, or on close), so the
    copy's files are removed again while that window is closed."""
    return lambda: _remove_copy_files(entry)


# --- Continue a session in another account ---------------------------------- #
# Claude Desktop's own link: it imports a conversation from the shared ~/.claude/projects folder
# into the account that receives it and opens it there, even while that window is running. So a
# move writes nothing into the other account's profile: its Claude Desktop does that itself. If the
# account already has the conversation, Desktop opens that copy instead of adding a second one.
RESUME_LINK = "claude://resume?session={0}"
_CLI_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
# Every Claude Code process, whatever account started it, registers here: <pid>.json holds the
# conversation it has open and whether it is answering ("busy") or waiting ("idle").
_RUNNING_DIR = Path.home() / ".claude" / "sessions"


@dataclass(frozen=True)
class SessionRun:
    """A Claude Code process that has a conversation open right now."""

    key: str      # account key, MAIN_KEY, or "" for a `claude` started in a terminal
    busy: bool    # answering right now, not only loaded and waiting for a message


def _run_owner(exe: str) -> str:
    """The account whose Claude Code binary this is: each account runs its own copy."""
    parts = [p.casefold() for p in Path(exe).parts]

    def under(root: Path | None) -> bool:
        rp = [p.casefold() for p in root.parts] if root is not None else []
        return bool(rp) and len(parts) > len(rp) and parts[:len(rp)] == rp

    profiles = engine.PROJECT_DIR / engine.CLAUDE.profiles_dirname
    if under(profiles):
        return Path(exe).parts[len(profiles.parts)]
    if under(engine.default_slot_dir(engine.CLAUDE)):
        return MAIN_KEY
    return ""


def _registry() -> list[dict]:
    """Every readable entry of Claude Code's registry of running sessions."""
    try:
        files = list(_RUNNING_DIR.glob("*.json"))
    except OSError:
        return []
    out = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("pid"), int):
            out.append(data)
    return out


def _live_runs(entries: list[dict]) -> list[tuple[str, SessionRun]]:
    """(conversation id, run) for the entries whose process is still Claude Code. A file whose
    process is gone is ignored, so a crash never leaves a session looking busy forever."""
    if not entries:
        return []                                   # nothing to match: no process scan
    live = {pid: exe for pid, _, exe, _ in (winproc.list_processes("claude.exe") or [])}
    return [(str(d.get("sessionId") or ""), SessionRun(_run_owner(live[d["pid"]]), d.get("status") == "busy"))
            for d in entries if d["pid"] in live]


def session_runs(cli_session_id: str) -> list[SessionRun]:
    """Which accounts have this conversation open right now, from Claude Code's own registry."""
    return [run for _, run in _live_runs([d for d in _registry() if d.get("sessionId") == cli_session_id])]


def running_sessions() -> dict[str, list[SessionRun]]:
    """Every conversation open right now, by its id: one read of the registry for a whole list."""
    out: dict[str, list[SessionRun]] = {}
    for cli, run in _live_runs(_registry()):
        out.setdefault(cli, []).append(run)
    return out


def live_session_states() -> list[tuple[str, str, str, str]]:
    """(conversation id, account key, status, session name) for each open Claude Code session: the
    same registry as running_sessions(), read the same way (a few milliseconds). Status is Claude
    Code's own: "busy" (working), "waiting" (needs you: a permission, a question) or "idle"."""
    entries = _registry()
    if not entries:
        return []
    live = {pid: exe for pid, _, exe, _ in (winproc.list_processes("claude.exe") or [])}
    return [(str(d.get("sessionId") or ""), _run_owner(live[d["pid"]]), str(d.get("status") or "idle"),
             str(d.get("name") or "")) for d in entries if d["pid"] in live]


def busy_where(runs: list[SessionRun]) -> str:
    """Name of the place where the session is answering right now, or "" when it is not."""
    busy = next((r for r in runs if r.busy), None)
    if busy is None:
        return ""
    return effective_display_name(busy.key, get_profile_alias(busy.key)) if busy.key else tr('الطرفية')


def busy_message(title: str, where: str) -> str:
    return tr('الجلسة «{0}» تعمل الآن في {1}. انتظر حتى تنتهي أو أوقفها، ثم انقلها.', title, where)


@claude_hold.guarded
def open_link_in_account(key: str, url: str) -> None:
    """Hand a claude:// link to one account's Claude Desktop. A running window takes it at once
    (Windows passes it to the open instance); a closed account starts with it."""
    if key != MAIN_KEY:
        was_open = bool(find_profile_windows().get(key))
        launch_with_callback(key, url)
        if not was_open:
            threading.Thread(target=_stamp_when_ready, args=(key,), daemon=True).start()
        return
    engine.set_app(engine.CLAUDE, persist=False)
    exe = engine.find_app_exe(app=engine.CLAUDE)
    if exe is None:
        raise engine.AppNotFound(engine.CLAUDE)
    engine.spawn_app([str(exe), "--", normalize_callback_url(url)])            # its own program, not our child


def open_session_in_account(key: str, cli_session_id: str) -> None:
    """Open a conversation from ~/.claude/projects in this account's Code tab."""
    if not _CLI_ID_RE.match(cli_session_id or ""):
        raise ValueError(tr('رقم الجلسة غير صالح.'))
    open_link_in_account(key, RESUME_LINK.format(cli_session_id))


IMPORT_WAIT_SECONDS = 20.0     # an open window lists an imported session in ~2 s; a closed one starts first


def _account_session_dirs(key: str) -> list[Path]:
    snap = next((s for s in list_account_snapshots(fetch_usage=False, use_disk_cache=False) if s.key == key), None)
    if snap is None or snap.userdata_dir is None:
        return []
    return [d for _, _, d in _session_org_dirs(snap.userdata_dir)]


def _lists_session(dirs: list[Path], cli_session_id: str) -> bool:
    """True when one of these session folders already has an entry for the conversation."""
    for folder in dirs:
        if (folder / f"local_{cli_session_id}.json").is_file():
            return True
        for f in folder.glob("local_*.json"):
            try:
                if json.loads(f.read_text(encoding="utf-8")).get("cliSessionId") == cli_session_id:
                    return True
            except (OSError, ValueError, AttributeError):
                continue
    return False


def _wait_for_entry(key: str, cli_session_id: str, timeout: float) -> bool:
    """Wait for the account's Claude Desktop to write the entry it makes when it takes the link."""
    deadline = time.monotonic() + timeout
    while True:
        dirs = _account_session_dirs(key)
        if any((d / f"local_{cli_session_id}.json").is_file() for d in dirs):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


@claude_hold.guarded
def deliver_session(key: str, cli_session_id: str, fallback: Callable[[], bool] | None = None,
                    *, timeout: float = IMPORT_WAIT_SECONDS) -> str:
    """Open a conversation in `key` through the resume link, and check that its Desktop took it.

    "opened": the account lists it now (or listed it already). If the link was not taken (an older
    Claude Desktop, or a question there was declined), `fallback` adds the entry the old way and
    the answer is "written": that window must restart to show it. "not_opened" when there is no
    fallback, when it wrote nothing, and always for Main, which is never written to."""
    listed = _lists_session(_account_session_dirs(key), cli_session_id)
    open_session_in_account(key, cli_session_id)
    if listed or _wait_for_entry(key, cli_session_id, timeout):
        status = "opened"
    elif key == MAIN_KEY or fallback is None or not fallback():
        return "not_opened"
    else:
        status = "written"
    for row in pending_archives():             # it goes on here again: not to be archived here any more
        path = Path(str(row["file"]))
        try:
            if row["key"] == key and _entry_cli(path) == cli_session_id:
                _set_pending_archive(key, path, False)
        except OSError:
            continue                           # apply_pending_archives sees by the move's log that it came back
    return status


# --- The model and effort a session goes on with ------------------------------ #
# Each session's entry keeps the model and effort its window's picker shows ("model", "effort").
# When Claude Desktop opens a session from a link it builds a new entry itself: the model comes from
# the transcript's last reply and the effort is not carried at all, so a moved session used to go on
# at that account's default effort (and an older model when the picker had changed since the last
# reply). Desktop reads entries only when it starts (no file watcher), so the values are written into
# the entry while that window is closed: before it opens for a closed account, or during a short
# restart of an open, idle one. Main is never written to.
_STALE_ENTRY_KEYS = ("remoteMcpServersConfig", "promptAppendSnapshot", "toolSurfaceSnapshot",
                     "cliMcpAppServerNames", "connectorKeyHolders", "bridgeSessionId", "bridgeSessionUrl",
                     "bridgeEpoch", "spawnSeed", "queryCrashes", "surfaceNoticeUuid")
_SETTING_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\[\]-]{0,63}$")


def _last_reply_settings(cli_session_id: str, cwd: str) -> tuple[str, str]:
    """(model, effort) of the transcript's last reply, read from its end only."""
    path = find_cli_jsonl_path(cli_session_id, cwd)
    if path is None:
        return "", ""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 512 * 1024))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return "", ""
    for line in reversed(tail):
        if '"assistant"' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("type") != "assistant":
            continue
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        model = str(rec.get("requestedModel") or msg.get("model") or "")
        return (model if model != "<synthetic>" else ""), str(rec.get("effort") or "")
    return "", ""


def session_settings(session: CodeSessionEntry) -> tuple[str, str]:
    """(model, effort) the session was being used with: what its window's picker shows, else what
    its last reply ran on. "" for a value nobody chose (that account's default then)."""
    try:
        data = json.loads(session.file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    model, effort = str(data.get("model") or ""), str(data.get("effort") or "")
    if not model or not effort:
        last_model, last_effort = _last_reply_settings(session.cli_session_id, session.cwd)
        model, effort = model or last_model, effort or last_effort
    clean = lambda v: v if _SETTING_RE.match(v) else ""          # noqa: E731
    return clean(model), clean(effort)


def _entry_for(key: str, cli_session_id: str) -> Path | None:
    for folder in _account_session_dirs(key):
        direct = folder / f"local_{cli_session_id}.json"
        if direct.is_file():
            return direct
        for f in folder.glob("local_*.json"):
            try:
                if json.loads(f.read_text(encoding="utf-8")).get("cliSessionId") == cli_session_id:
                    return f
            except (OSError, ValueError, AttributeError):
                continue
    return None


def entry_settings(key: str, cli_session_id: str) -> tuple[str, str] | None:
    """(model, effort) of this conversation's entry in `key`, or None when it has none."""
    path = _entry_for(key, cli_session_id)
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return (str(data.get("model") or ""), str(data.get("effort") or "")) if isinstance(data, dict) else None


def settings_match(key: str, cli_session_id: str, model: str, effort: str) -> bool:
    have = entry_settings(key, cli_session_id)
    return have is not None and (not model or have[0] == model) and (not effort or have[1] == effort)


def set_entry_settings(key: str, cli_session_id: str, model: str, effort: str) -> bool:
    """Write the model and effort into this conversation's entry in `key`. Only while that window is
    closed (it would write its own copy over this one). Never Main."""
    if key == MAIN_KEY or not (model or effort) or not session_format.writable():
        return False
    path = _entry_for(key, cli_session_id)
    if path is None:
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    if model:
        data["model"] = model
    if effort:
        data["effort"] = effort
    engine._write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
    return True


def prewrite_entry(session: CodeSessionEntry, target_key: str, model: str, effort: str) -> bool:
    """Before a closed account opens a moved conversation: give it the entry Desktop would make,
    named and keyed as Desktop names it (local_<conversation>), with the session's model and effort.
    Desktop then finds it as it starts and the link only opens it. Add-only: an entry already there
    is updated in place; one the owner deleted in that account is respected (returns False)."""
    if target_key == MAIN_KEY or not session.cli_session_id or not session_format.writable():
        return False
    existing = _entry_for(target_key, session.cli_session_id)
    if existing is not None:                   # it goes on there now: out of that account's archive too
        try:
            set_session_archived(existing, False)
        except (OSError, ValueError):
            pass
        set_entry_settings(target_key, session.cli_session_id, model, effort)
        return True
    try:
        _, _, dest_org_dir = _resolve_target_session_dir(session, target_key)
    except (OSError, ValueError, RuntimeError):
        return False                         # no Code folder there yet: its Desktop imports it itself
    cli = session.cli_session_id
    if any(cli in item.name for item in dest_org_dir.glob("deleted_*")):
        return False
    try:
        data = json.loads(session.file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    data = session_format.portable(data)
    for stale in _STALE_ENTRY_KEYS:
        data.pop(stale, None)
    now_ms = int(time.time() * 1000)
    data.update({"sessionId": f"local_{cli}", "cliSessionId": cli, "isArchived": False,
                 "lastFocusedAt": now_ms, "adoptedFromOtherSurface": True})
    data.pop("archiveSetAtMs", None)
    if model:
        data["model"] = model
    if effort:
        data["effort"] = effort
    engine._write_atomic(dest_org_dir / f"local_{cli}.json",
                         json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
    return True


def keep_session_settings(key: str, cli_session_id: str, model: str, effort: str) -> str:
    """After a move that an open window took through the link, make its entry carry the session's
    model and effort. "kept" (already right, or written while that window was closed), "later"
    (its window is open: it is never closed for this, the move's message says what to pick), "main"
    (never written to), or "" when there is nothing to carry."""
    if not (model or effort):
        return ""
    if settings_match(key, cli_session_id, model, effort):
        return "kept"
    if key == MAIN_KEY:
        return "main"
    if window_plan(key) != "done" or not session_format.writable():
        # The window is open: never closed for this (the owner's choice). Desktop reads entries only
        # when it starts and writes its own over them, so nothing is written into an open one: the
        # session goes on at Desktop's starting effort and the move's message names what to pick.
        return "later"
    return "kept" if set_entry_settings(key, cli_session_id, model, effort) else ""


def settings_note(model: str, effort: str, kept: str) -> str:
    """One line for the move's result about the model and effort; "" when they came over."""
    if kept not in ("later", "main") or not (model or effort):
        return ""
    pick = " · ".join(x for x in (model, effort) if x)
    return tr('اختر في نافذته: {0} (الموديل والجهد الذي كانت تعمل به).', pick)


@claude_hold.guarded
def deliver_compact(res: dict, target_key: str, *, timeout: float = IMPORT_WAIT_SECONDS) -> tuple[str, str]:
    """Open a compact copy (compact_relay_code_session with write_entry=False) in `target_key`, on the
    model and effort it was made with. (delivery as deliver_session says it, keep_session_settings).
    An account that is not running gets the entry first, so it opens the copy with them as it starts."""
    cli = str(res.get("cli") or "")
    model, effort = str(res.get("model") or ""), str(res.get("effort") or "")
    if not cli:
        return "not_opened", ""
    if target_key != MAIN_KEY and not account_running(target_key) and write_relay_entry(res):
        open_session_in_account(target_key, cli)
        return "opened", "kept"
    delivery = deliver_session(target_key, cli, lambda: write_relay_entry(res), timeout=timeout)
    kept = keep_session_settings(target_key, cli, model, effort) if delivery == "opened" else ""
    return delivery, kept


def write_relay_entry(res: dict) -> bool:
    """Fallback for a compact relay made with write_entry=False: write the list entry it skipped."""
    entry, dest = res.get("entry"), res.get("dest_file")
    if not isinstance(entry, dict) or not dest or not session_format.writable():
        return False
    path = Path(str(dest))
    if not path.exists():
        engine._write_atomic(path, json.dumps(entry, ensure_ascii=False, indent=2).encode("utf-8"))
    return True


@claude_hold.guarded
def resume_in_account(session: CodeSessionEntry, target_key: str, *,
                      timeout: float = IMPORT_WAIT_SECONDS) -> dict[str, object]:
    """Continue the same conversation in another account, with nothing copied.

    Refused while the session is answering somewhere: two accounts writing one conversation
    would split it. "source_open" says the source account still has it loaded, so the user
    is told to carry on in the new account only. "status" is deliver_session's answer; when the
    link was not taken the session's entry is copied over the old way ("written")."""
    if target_key == session.source_key:
        raise ValueError(tr('الحساب الهدف هو نفس الحساب المصدر.'))
    if find_cli_jsonl_path(session.cli_session_id, session.cwd) is None:
        raise RuntimeError(tr('لم يتم العثور على سجل المحادثة المحلي (.jsonl) لهذه الجلسة.'))
    runs = session_runs(session.cli_session_id)
    where = busy_where(runs)
    if where:
        raise RuntimeError(busy_message(session.title, where))
    model, effort = session_settings(session)
    if target_key != MAIN_KEY and not account_running(target_key) \
            and prewrite_entry(session, target_key, model, effort):
        open_session_in_account(target_key, session.cli_session_id)   # it starts with that entry
        status, kept = "opened", "kept"
    else:
        status = deliver_session(
            target_key, session.cli_session_id,
            lambda: relay_code_session(session, target_key) in ("copied", "already_exists"), timeout=timeout)
        kept = keep_session_settings(target_key, session.cli_session_id, model, effort) if status == "opened" else ""

    if status == "opened":                    # a fallback copy logs itself as "raw"
        def _log(meta: dict) -> None:
            log = meta.get("relay_log")
            if not isinstance(log, list):
                log = []
                meta["relay_log"] = log
            log.append({"title": session.title, "source_key": session.source_key, "target_key": target_key,
                        "ts": time.time(), "mode": "resume", "cli": session.cli_session_id,
                        "source_file": str(session.file_path), "raw_tokens": int(session.raw_tokens or 0)})
            del log[:-100]

        _mutate_studio_meta(_log)
    return {"status": status, "source_open": any(r.key == session.source_key for r in runs),
            "model": model, "effort": effort, "settings": kept}


# --- Archive the session a move left behind ---------------------------------- #
# The same two marks Claude Desktop's own Archive button leaves: isArchived (with archiveSetAtMs)
# in the session's entry, and its id in the folder's archived-sessions.idx, a list Desktop reads
# to skip archived entries when it starts. Desktop keeps its session list in memory and does not
# look at the files again while it runs, so an open window shows the change only after a restart,
# and the archive is written while that window is closed (restart_account's `between`).
# Desktop's button also marks the shared transcript in ~/.claude, which can archive the same
# conversation in another account that opened it; this writes only the one account's entry.
ARCHIVE_INDEX = "archived-sessions.idx"


def set_session_archived(path: Path, archived: bool) -> bool:
    """Archive (or bring back) one Code session entry in its own account. False if it already was.
    Raises session_format.FormatChanged (a ValueError) while Claude's files are not written to."""
    if not archived and any(r.get("file") == str(path) for r in pending_archives()):
        _set_pending_archive("", path, False)          # brought back before its window closed: never archived
        if not session_format.writable():
            return False
    session_format.require()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not str(data.get("sessionId") or path.stem).startswith("local_"):
        raise ValueError(tr('ملف الجلسة غير صالح.'))
    changed = bool(data.get("isArchived")) != archived
    if changed:
        data["isArchived"] = archived
        data["archiveSetAtMs"] = int(time.time() * 1000)
        data.pop("archivedInTerminalAtMs", None)
        engine._write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
    idx_path = path.parent / ARCHIVE_INDEX
    try:
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        idx = None                       # none yet: Desktop reads every entry, nothing to keep in step
    ids = idx.get("archived") if isinstance(idx, dict) and idx.get("v") == 1 else None
    if isinstance(ids, list) and (path.stem in ids) != archived:
        kept = sorted({str(i) for i in ids if i != path.stem} | ({path.stem} if archived else set()))
        engine._write_atomic(idx_path, json.dumps({"v": 1, "archived": kept}, separators=(",", ":")).encode("utf-8"))
    return changed


def _account_running_turn(key: str) -> bool:
    """True while any Claude Code session of this account is answering."""
    busy = [d for d in _registry() if d.get("status") == "busy"]
    return any(run.key == key for _, run in _live_runs(busy))


ARCHIVE_PREF = "relay_archive_source"
_ARCHIVE_DEFAULT_MARK = "relay_archive_default_v2"


def archive_on_move() -> bool:
    """Archive the session a move leaves behind, so it never shows in two accounts at once.

    On by default. An install from before 1.0.8 had it off by default, and the owner asked for it on
    for every move: the first look switches it on once (the mark keeps a later "off" the owner chose).
    The mark is looked at again inside the change, so a read that failed never switches it back on; and
    while the settings cannot be read at all, nothing is archived on a guess."""
    prefs = load_studio_meta().get("prefs")
    if isinstance(prefs, dict) and prefs.get(_ARCHIVE_DEFAULT_MARK):
        return bool(prefs.get(ARCHIVE_PREF, True))
    wanted = False

    def _apply(meta: dict) -> None:
        nonlocal wanted
        prefs = meta.get("prefs")
        if not isinstance(prefs, dict):
            prefs = meta["prefs"] = {}
        if not prefs.get(_ARCHIVE_DEFAULT_MARK):
            prefs[ARCHIVE_PREF] = prefs[_ARCHIVE_DEFAULT_MARK] = True
        wanted = bool(prefs.get(ARCHIVE_PREF, True))

    try:
        _mutate_studio_meta(_apply)
    except OSError:
        pass
    return wanted


def archive_left_session(session: CodeSessionEntry) -> str:
    """Archive the session a move left behind, in its own account only.

    "main": not touched, Main is never written to (archive it there by hand).
    "running": not touched, it is answering in that account and its window would write over it.
    "done": archived; that account's Claude is not running, so its list no longer shows it.
    "pending": it is running (a window hidden to the tray counts) and is never closed for this: the
               archive waits in the studio's list and is written once it has ended
               (apply_pending_archives), so it opens without it. Desktop keeps its list in memory and
               saves it on close, so an archive written while it runs would neither show nor last."""
    key = session.source_key
    if key == MAIN_KEY:
        return "main"
    if any(r.key == key and r.busy for r in session_runs(session.cli_session_id)):
        return "running"
    _note_archived(session)
    if account_running(key) or not session_format.writable():
        _set_pending_archive(key, session.file_path, True)
        return "pending"
    set_session_archived(session.file_path, True)
    return "done"


# The archives waiting for their account's Claude to end (studio_meta "archive_pending").
_PENDING_ARCHIVES = "archive_pending"


def _set_pending_archive(key: str, path: Path, wanted: bool) -> None:
    def _apply(meta: dict) -> None:
        rows = [r for r in meta.get(_PENDING_ARCHIVES) or [] if isinstance(r, dict) and r.get("file") != str(path)]
        if wanted:
            rows.append({"key": key, "file": str(path), "ts": time.time()})
        if rows:
            meta[_PENDING_ARCHIVES] = rows
        else:
            meta.pop(_PENDING_ARCHIVES, None)

    _mutate_studio_meta(_apply)


def pending_archives() -> list[dict]:
    rows = load_studio_meta().get(_PENDING_ARCHIVES)
    return [r for r in rows if isinstance(r, dict) and r.get("key") and r.get("file")] if isinstance(rows, list) else []


def _entry_cli(path: Path) -> str:
    """The conversation a session entry lists, "" when it is damaged. OSError when it cannot be read now."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return ""
    return str(data.get("cliSessionId") or "") if isinstance(data, dict) else ""


def _came_back(row: dict) -> bool:
    """True when a later move brought the conversation back to the account its archive waits for."""
    log, cli = load_studio_meta().get("relay_log"), _entry_cli(Path(str(row["file"])))
    return bool(cli) and isinstance(log, list) and any(
        isinstance(x, dict) and x.get("cli") == cli and x.get("target_key") == row["key"]
        and float(x.get("ts") or 0) > float(row.get("ts") or 0) for x in log)


def apply_pending_archives() -> int:
    """Archive the sessions moves left behind in accounts whose Claude was running then and is not now
    (the owner quit it, or it ended): it opens next time without them. A session that went away, or
    came back to that account, meanwhile is dropped from the list; one whose file is held by another
    program right now waits for the next look. Called from the studio's regular account read; cheap
    when nothing waits. Returns how many were archived."""
    rows = pending_archives()
    if not rows or not session_format.writable():
        return 0
    running = {key: account_running(key) for key in {str(row["key"]) for row in rows}}
    done = 0
    for row in rows:
        key, path = str(row["key"]), Path(str(row["file"]))
        if running[key]:
            continue                                   # still running: never touched
        if row not in pending_archives():
            continue                                   # a move brought it back since the list was read
        try:
            if path.is_file() and not _came_back(row):
                set_session_archived(path, True)
                done += 1
        except (OSError, session_format.FormatChanged):
            continue
        except ValueError:
            pass                                       # a damaged entry: nothing to archive
        _set_pending_archive(key, path, False)
    return done


def window_plan(key: str) -> str:
    """How an account's window comes to show a change to its session files: "done" when its Claude is
    not running (it reads them when it opens), "restart" when it is running and idle, with a window or
    hidden in the tray, "later" when a session there is answering (never cut short: the change shows
    on its next restart)."""
    if not account_running(key):
        return "done"
    return "later" if _account_running_turn(key) else "restart"


def archive_later(session: CodeSessionEntry) -> Callable[[], bool]:
    """The write for restart_account's `between`: the window may have saved the entry on close."""
    return lambda: set_session_archived(session.file_path, True)


FRONT_AGAIN_SECONDS = 40.0      # a relaunched window shows up within ~20 s


def front_again(behind_key: str, front_key: str, *, timeout: float = FRONT_AGAIN_SECONDS) -> bool:
    """After restarting `behind_key` (the account the session left), put `front_key` (where it
    went on) back in front: a relaunched Claude window takes the foreground when it shows up.
    Only when the relaunched window really is in front, so a window the user picked meanwhile
    stays where it is. True when `front_key` was brought back."""
    deadline = time.monotonic() + timeout
    while True:
        windows = find_profile_windows()
        if _USER32.GetForegroundWindow() in (windows.get(behind_key) or []):
            front = windows.get(front_key) or []
            return bool(front) and focus_hwnd(front[0])
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


def _note_archived(session: CodeSessionEntry) -> None:
    """Mark the newest move of this session as one that archived it, so undo brings it back."""
    source = str(session.file_path)

    def _apply(meta: dict) -> None:
        relays, log = meta.get("compact_relays"), meta.get("relay_log")
        records = [x for x in relays.values() if isinstance(x, dict)] if isinstance(relays, dict) else []
        records += [x for x in log if isinstance(x, dict)] if isinstance(log, list) else []
        mine = [x for x in records if x.get("source_file") == source]
        if mine:
            max(mine, key=lambda x: float(x.get("ts") or 0))["archived_source"] = True

    _mutate_studio_meta(_apply)
