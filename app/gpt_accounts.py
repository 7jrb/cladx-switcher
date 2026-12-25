# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""ChatGPT accounts: each in its own ChatGPT window, all open at once, like the Claude accounts.

ChatGPT for Windows (the OpenAI.Codex package, app\\ChatGPT.exe) keeps its sign-in and its local chats
and projects in CODEX_HOME (~\\.codex), and its window's browser data in CODEX_ELECTRON_USER_DATA_PATH.
When that path is set it skips its one-window lock, so every account here runs its own ChatGPT beside
the others:

    CodexProfiles\\<name>\\.codex      CODEX_HOME: auth.json, state_5.sqlite (chats, projects), sessions\\
    CodexProfiles\\<name>\\electron    the window's own browser data (--user-data-dir points here too)

The user's own ChatGPT (~\\.codex, started from the Start menu) is "Main": it is only read (its usage,
and its chats and projects as the source of a copy), never written, and its sign-in is never touched.

Sign-in happens in the account's own window, the way ChatGPT does it; the studio never refreshes a
token itself (a refresh token is good for one use, so a second user would sign the window out).
Usage is one request per account to chatgpt.com's own usage endpoint, under the app's own name.
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path

import engine

MAIN_KEY = "__gpt_main__"
APP = engine.CODEX
ALIASES_PREF = "gpt_aliases"
# The processes of one ChatGPT window: the window itself and the Codex engine it runs for its chats.
_TREE_EXES = ("ChatGPT.exe", "codex.exe", "codex-code-mode-host.exe", "codex-command-runner.exe")
CLOSE_WAIT = 15.0             # a closed window's engine lets go of its files within a few seconds


class GptError(RuntimeError):
    """Something the user can act on; the message says what."""


# --- where things are -------------------------------------------------------- #
def profiles_root() -> Path:
    return engine.PROJECT_DIR / APP.profiles_dirname


def main_home() -> Path:
    return engine.codex_main_home()


def home_of(key: str) -> Path:
    """The account's CODEX_HOME: its sign-in, chats and projects."""
    return main_home() if key == MAIN_KEY else profiles_root() / key / ".codex"


def userdata_of(key: str) -> Path | None:
    return None if key == MAIN_KEY else profiles_root() / key / "electron"


def account_keys() -> list[str]:
    """The added accounts, by folder name (Main is not one of them)."""
    root = profiles_root()
    try:
        entries = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.casefold())
    except OSError:
        return []
    return [p.name for p in entries if not p.name.startswith(".") and engine.valid_profile_name(p.name)]


def exists(key: str) -> bool:
    return key == MAIN_KEY or key in account_keys()


# --- who is signed in (read from the account's own auth.json, never shown in full) -------------- #
def _claims(token: str) -> dict:
    try:
        payload = token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, IndexError, AttributeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def identity(home: Path) -> dict:
    """{"signed_in", "email", "plan", "account_id", "user_id"} of the account's saved sign-in. The
    e-mail is for matching only (the window's title, a duplicate check); it is never printed."""
    out = {"signed_in": False, "email": "", "plan": "", "account_id": "", "user_id": ""}
    try:
        saved = json.loads((home / "auth.json").read_text("utf-8"))
    except (OSError, ValueError):
        return out
    tokens = saved.get("tokens") if isinstance(saved, dict) else None
    if not isinstance(tokens, dict) or not tokens.get("access_token") or not tokens.get("refresh_token"):
        return out
    claims = _claims(tokens.get("id_token") or "")
    auth = claims.get("https://api.openai.com/auth")
    auth = auth if isinstance(auth, dict) else {}
    out.update(signed_in=True,
               email=str(claims.get("email") or ""),
               plan=str(auth.get("chatgpt_plan_type") or ""),
               account_id=str(tokens.get("account_id") or auth.get("chatgpt_account_id") or ""),
               user_id=str(auth.get("chatgpt_user_id") or auth.get("user_id") or ""))
    return out


# --- names ------------------------------------------------------------------- #
def get_alias(key: str) -> str:
    import studio_core

    aliases = studio_core.get_studio_pref(ALIASES_PREF, {})
    value = aliases.get(key) if isinstance(aliases, dict) else None
    return value.strip() if isinstance(value, str) else ""


def set_alias(key: str, alias: str) -> str:
    """The name shown for the account. Its folder keeps its name: the chats inside it point at their
    files by full path, so renaming the folder would lose them."""
    import studio_core

    alias = " ".join(str(alias or "").split())[:40]
    aliases = studio_core.get_studio_pref(ALIASES_PREF, {})
    aliases = dict(aliases) if isinstance(aliases, dict) else {}
    if alias:
        aliases[key] = alias
    else:
        aliases.pop(key, None)
    studio_core.set_studio_pref(ALIASES_PREF, aliases)
    return alias


def display_name(key: str) -> str:
    alias = get_alias(key)
    if alias:
        return alias
    if key == MAIN_KEY:
        from i18n import tr

        return tr('الحساب الأساسي')
    return key


# --- accounts ---------------------------------------------------------------- #
@dataclass
class GptAccount:
    key: str
    name: str
    home: Path
    is_main: bool
    signed_in: bool
    plan: str = ""
    pids: list[int] = field(default_factory=list)
    email: str = field(default="", repr=False)          # matching only; never printed

    @property
    def running(self) -> bool:
        return bool(self.pids)


def list_accounts(*, include_main: bool = True, running_now: dict[str, list[int]] | None = None) -> list[GptAccount]:
    """Main (when ChatGPT is installed or was signed in here) first, then the added accounts."""
    if running_now is None:
        try:
            running_now = running()
        except Exception:  # noqa: BLE001 - a failed process scan shows every account as closed
            running_now = {}
    keys = account_keys()
    if include_main and (main_home().joinpath("auth.json").is_file() or engine.find_app_exe(app=APP) is not None):
        keys = [MAIN_KEY, *keys]
    out = []
    for key in keys:
        home = home_of(key)
        who = identity(home)
        out.append(GptAccount(key=key, name=display_name(key), home=home, is_main=key == MAIN_KEY,
                              signed_in=who["signed_in"], plan=who["plan"], email=who["email"],
                              pids=list(running_now.get(key, []))))
    return out


def create_account(name: str) -> Path:
    """A new, empty account folder. Its window opens next, and the user signs in there."""
    from i18n import tr

    name = (name or "").strip()
    if not engine.valid_profile_name(name):
        raise GptError(tr('اسم غير صالح. استخدم حروفاً وأرقاماً بدون الرموز \\ / : * ? " < > |'))
    if any(k.casefold() == name.casefold() for k in account_keys()):
        raise GptError(tr('يوجد حساب ChatGPT بهذا الاسم.'))
    base = profiles_root() / name
    (base / ".codex").mkdir(parents=True, exist_ok=True)
    (base / "electron").mkdir(parents=True, exist_ok=True)
    return base


def duplicate_of(key: str) -> str | None:
    """Another added account signed in with the same ChatGPT login (same person, same workspace): a
    sign-in that picked the remembered account instead of "Use another account". The main ChatGPT
    is left out: the same login added beside it is how its chats get a place to move to."""
    me = identity(home_of(key))
    if key == MAIN_KEY or not me["signed_in"]:
        return None
    for other in account_keys():
        if other == key:
            continue
        them = identity(home_of(other))
        if them["signed_in"] and them["email"].casefold() == me["email"].casefold() \
                and them["account_id"] == me["account_id"]:
            return other
    return None


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def _to_recycle_bin(path: Path) -> bool:
    """Send a folder to the Recycle Bin (it can be restored from there). False if Windows would not."""
    if os.name != "nt":
        return False
    op = _SHFILEOPSTRUCTW()
    op.wFunc = 3                                            # FO_DELETE
    op.pFrom = str(path) + "\0"
    op.fFlags = 0x40 | 0x10 | 0x4 | 0x400                   # ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI
    try:
        result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    except OSError:
        return False
    return result == 0 and not op.fAnyOperationsAborted and not path.exists()


def delete_account(key: str) -> None:
    """Send the account's folder to the Recycle Bin. Main is never deleted; an open window is closed first."""
    from i18n import tr

    if key == MAIN_KEY:
        raise GptError(tr('الحساب الأساسي لا يُحذف من هنا أبداً.'))
    if key not in account_keys():
        raise GptError(tr('الحساب غير موجود.'))
    if running().get(key):
        raise GptError(tr('أغلق نافذة هذا الحساب أولاً.'))
    if not _to_recycle_bin(profiles_root() / key):
        raise GptError(tr('تعذر نقل مجلد الحساب إلى سلة المحذوفات. أغلق كل ما يستخدمه وجرّب مرة ثانية.'))
    set_alias(key, "")


# --- open windows -------------------------------------------------------------- #
def _norm(path: Path | str) -> str:
    text = str(path)
    if text.startswith("\\\\?\\"):
        text = text[4:]
    return os.path.normcase(os.path.normpath(text)).rstrip("\\/")


def _profile_of(data: Path, root: str) -> str | None:
    """The account whose --user-data-dir this is: <root>\\<name>\\electron (or <root>\\<name>), in the
    case Windows compares names in (running() maps it back to the folder's own spelling)."""
    text = _norm(data)
    parent = os.path.dirname(text)
    if os.path.basename(text) == "electron" and os.path.dirname(parent) == root:
        return os.path.basename(parent)
    if parent == root:
        return os.path.basename(text)
    return None


def running() -> dict[str, list[int]]:
    """Each open ChatGPT window's own process, by account (MAIN_KEY for the user's own ChatGPT)."""
    root = _norm(profiles_root())
    known = {k.casefold(): k for k in account_keys()}
    out: dict[str, list[int]] = {}
    for _app, pid, exe_path, cmd in engine._processes(APP):
        if "--type=" in cmd.lower():
            continue                                         # a helper of some window, not the window
        data = engine._user_data_dir(cmd)
        if data is None:
            if engine._is_packaged_exe(exe_path, APP):
                out.setdefault(MAIN_KEY, []).append(pid)
            continue
        name = _profile_of(data, root)
        if name is not None:
            out.setdefault(known.get(name.casefold(), name), []).append(pid)
    return out


def _process_tree(pids: list[int]) -> set[int]:
    """These processes and everything they started (the window's helpers and its Codex engine)."""
    import winproc

    children: dict[int, list[int]] = {}
    for name in _TREE_EXES:
        for pid, parent, _exe, _cmd in winproc.list_processes(name) or []:
            children.setdefault(parent, []).append(pid)
    found, todo = set(), list(pids)
    while todo:
        pid = todo.pop()
        if pid in found:
            continue
        found.add(pid)
        todo.extend(children.get(pid, []))
    return found


def _class_of(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(128)
    ctypes.windll.user32.GetClassNameW(hwnd, buf, 128)
    return buf.value


def _main_windows(pids: set[int], *, shown: bool) -> list[int]:
    """The account's ChatGPT window(s): its own titled, unowned browser window, on screen or not."""
    import studio_core

    user32 = ctypes.windll.user32
    return [h for h in studio_core._windows_of_pids(pids)
            if user32.GetWindowTextLengthW(h) > 0 and user32.GetWindow(h, 4) == 0
            and _class_of(h) == "Chrome_WidgetWin_1" and bool(user32.IsWindowVisible(h)) == shown]


_WM_APP, _WM_LBUTTONDOWN, _WM_LBUTTONUP = 0x8000, 0x0201, 0x0202
TRAY_ICONS = range(1, 9)          # the id ChatGPT's tray icon was given (3 here), tried in turn
TRAY_WAIT = 0.6
_tray_icon: dict[int, int] = {}   # tray host window -> its icon's id, once a click on it worked


def _open_from_tray(pids: set[int]) -> bool:
    """Bring a window ChatGPT hid (its X keeps it running in the tray) back the way its tray icon
    does: a click there calls the app's own "open the main window". Showing the hidden window from
    outside puts it on screen, but ChatGPT goes on drawing it as hidden, at its old size and without
    its buttons. The click is the message the icon sends its host window (WM_APP + 1, the icon's id,
    a left click); an id that is not the icon's is ignored by the app."""
    import studio_core

    hosts = [h for h in studio_core._windows_of_pids(pids) if _class_of(h).endswith("NotifyIconHostWindow")]
    for host in hosts:
        known = _tray_icon.get(host)
        for icon in ([known] if known else []) + [i for i in TRAY_ICONS if i != known]:
            for button in (_WM_LBUTTONDOWN, _WM_LBUTTONUP):
                studio_core._send_message(host, _WM_APP + 1, icon, button, 1000)
            deadline = time.monotonic() + TRAY_WAIT
            while time.monotonic() < deadline:
                if _main_windows(pids, shown=True):
                    _tray_icon[host] = icon
                    return True
                time.sleep(0.05)
    return False


def focus_account(key: str, pids: list[int] | None = None) -> bool:
    """Bring the account's ChatGPT window to the front, from the tray when ChatGPT hid it."""
    import studio_core

    pids = set(pids if pids is not None else running().get(key, []))
    shown = _main_windows(pids, shown=True)
    if not shown and _open_from_tray(pids):
        shown = _main_windows(pids, shown=True)
    if not shown:                                   # no tray to ask: the window itself, as before
        shown = _main_windows(pids, shown=False)
    return any(studio_core.focus_hwnd(hwnd) for hwnd in shown[:1])


def find_windows() -> dict[str, list[int]]:
    """Each account's ChatGPT windows on screen, by account (for their titles: window_titles)."""
    import studio_core

    user32 = ctypes.windll.user32
    out: dict[str, list[int]] = {}
    for key, pids in running().items():
        for hwnd in studio_core._windows_of_pids(set(pids)):
            if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4) and user32.GetWindowTextLengthW(hwnd) > 0:
                out.setdefault(key, []).append(int(hwnd))
    return out


def app_window(hwnd: int) -> bool:
    """ChatGPT's own window: it draws its own title bar (no WS_CAPTION), so it is told by being an
    app window (WS_EX_APPWINDOW) that is neither a tool window nor click-through."""
    user32 = ctypes.windll.user32
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    ex = user32.GetWindowLongPtrW(hwnd, -20)
    return bool(ex & 0x00040000) and not ex & (0x00000080 | 0x00000020)


def title_labels() -> dict[str, tuple[str, str]]:
    """{account: ("ChatGPT · name", "")} for the window titles; nothing while there is no added
    account (the one ChatGPT then keeps its own title)."""
    keys = account_keys()
    if not keys:
        return {}
    return {key: (f"ChatGPT · {display_name(key)}", "") for key in [MAIN_KEY, *keys]}


def launch_env(key: str) -> dict[str, str]:
    """The environment ChatGPT starts with: nobody else's session, and this account's own folders."""
    import studio_core

    env = dict(os.environ)
    studio_core.sanitize_inherited_env(env)
    for name in list(env):
        if name.upper().startswith("CODEX_"):
            del env[name]                                   # a Codex session the studio was started from
    if key != MAIN_KEY:
        home, data = home_of(key), userdata_of(key)
        home.mkdir(parents=True, exist_ok=True)
        data.mkdir(parents=True, exist_ok=True)
        env["CODEX_HOME"] = str(home)
        env["CODEX_ELECTRON_USER_DATA_PATH"] = str(data)
    return env


def launch_args(key: str, exe: Path, thread_id: str = "") -> list[str]:
    args = [str(exe)]
    if key != MAIN_KEY:
        args.append(f"--user-data-dir={userdata_of(key)}")
    if thread_id:
        args.append(f"codex://threads/{thread_id}")
    return args


def open_account(key: str, *, thread_id: str = "") -> str:
    """Bring the account's ChatGPT to the front, or start it. "focused" or "launched"."""
    from i18n import tr

    if not exists(key):
        raise GptError(tr('الحساب غير موجود.'))
    pids = running().get(key, [])
    if pids and not thread_id and focus_account(key, pids):
        return "focused"
    exe = engine.find_app_exe(app=APP)
    if exe is None:
        raise GptError(tr('تطبيق ChatGPT غير مثبت على هذا الجهاز. ثبّته من Microsoft Store ثم جرّب مرة ثانية.'))
    if pids and key != MAIN_KEY:
        # a second start on the same folders would be a second window on one database: an added
        # account's open window is only brought forward (a chat link opens once it is closed)
        return "focused" if focus_account(key, pids) else "running"
    apply_default_mode(key)                         # the window is closed: its settings can be set
    # by the package's own name: started by its file path, ChatGPT has no package identity and cannot
    # start Skydive (its voice and computer control); the folders above still keep the accounts apart
    engine.spawn_app(launch_args(key, exe, thread_id), launch_env(key), APP, as_package=True)
    return "launched"


def close_account(key: str, *, wait: float = CLOSE_WAIT) -> bool:
    """Close the account's ChatGPT the way Windows does at sign-out (it saves and quits by itself),
    and wait for its Codex engine to let go of the chats database. True when all of it is gone."""
    import studio_core

    pids = running().get(key, [])
    if not pids:
        return True
    tree = _process_tree(pids)
    if not studio_core.end_session_close(pids):
        user32 = ctypes.windll.user32
        for hwnd in studio_core._windows_of_pids(set(pids)):
            user32.PostMessageW(hwnd, 0x0010, 0, 0)          # WM_CLOSE
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline and any(studio_core._pid_alive(p) for p in pids):
            time.sleep(0.2)
        engine._kill_pids([p for p in pids if studio_core._pid_alive(p)])
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if not any(studio_core._pid_alive(p) for p in tree):
            apply_default_mode(key)                 # a first sign-in is done by now: its mode can be set
            return True
        time.sleep(0.25)
    return not any(studio_core._pid_alive(p) for p in tree)


# --- the default Codex permission mode of an added account --------------------------------- #
FULL_ACCESS_PREF = "gpt_full_access_default"    # off until the owner turns it on
GLOBAL_STATE = ".codex-global-state.sqlite"
_FULL_ACCESS = {
    "agent-mode-by-host-id": {"local": "full-access"},
    "permission-selection-by-host-id:local": {"kind": "agent-mode", "agentMode": "full-access"},
}


def owner_scope(home: Path) -> str:
    """Where ChatGPT keeps the signed-in account's own window settings in .codex-global-state.sqlite:
    "electron-owner-atoms:" + sha256 of JSON [userId, accountId], as the app itself names it."""
    import hashlib

    who = identity(home)
    if not who["signed_in"] or not who["user_id"] or not who["account_id"]:
        return ""
    raw = json.dumps([who["user_id"], who["account_id"]], ensure_ascii=False, separators=(",", ":"))
    return "electron-owner-atoms:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def full_access_default() -> bool:
    import studio_core

    return studio_core.get_studio_pref(FULL_ACCESS_PREF, False) is True


def set_full_access_default(on: bool) -> None:
    """Turn the default on or off; on, every closed added account gets it at once."""
    import studio_core

    studio_core.set_studio_pref(FULL_ACCESS_PREF, bool(on))
    if on:
        open_now = running()
        for key in account_keys():
            if not open_now.get(key):
                apply_default_mode(key)


def apply_default_mode(key: str) -> bool:
    """Start Codex in Full access in this added account (while its window is closed): only when the
    owner turned the default on, and only while the account has no mode of its own (one picked in its
    window is never changed). Main is never touched. True when it was set now."""
    import sqlite3

    if key == MAIN_KEY or not full_access_default():
        return False
    home = home_of(key)
    scope, db = owner_scope(home), home / GLOBAL_STATE
    if not scope or not db.is_file():
        return False                                # not signed in, or never opened: next time
    try:
        con = sqlite3.connect(str(db), timeout=10, isolation_level=None)
    except sqlite3.Error:
        return False
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone():
            return False
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM settings WHERE scope = ? AND key = 'agent-mode-by-host-id'", (scope,)).fetchone():
            con.execute("ROLLBACK")
            return False                            # a mode of its own: left as it is
        for atom, value in _FULL_ACCESS.items():
            con.execute("INSERT OR REPLACE INTO settings (scope, key, value) VALUES (?, ?, ?)",
                        (scope, atom, json.dumps(value, separators=(",", ":"))))
        con.execute("INSERT OR IGNORE INTO settings (scope, key, value) VALUES ('global', ?, '{}')", (scope,))
        con.execute("COMMIT")
        return True
    except sqlite3.Error:
        if con.in_transaction:
            con.execute("ROLLBACK")
        return False
    finally:
        con.close()


# --- usage ------------------------------------------------------------------- #
USAGE_MIN_SECONDS = 5 * 60.0          # the shortest usage interval the settings offer
_BACKOFF_BASE, _BACKOFF_MAX = 180.0, 1800.0
_usage_lock = threading.Lock()
_usage_mem: dict[str, dict] = {}


def _usage_file() -> Path:
    return engine.RUNTIME_DIR / "gpt_usage.json"


def _identity_key(key: str) -> str:
    """The cache key: the account plus who is signed in there, so a new sign-in starts fresh."""
    import hashlib

    who = identity(home_of(key))
    raw = f"{key}|{who['user_id']}|{who['account_id']}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _load_usage_disk() -> dict:
    try:
        data = json.loads(_usage_file().read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_usage_disk(entry_key: str, entry: dict) -> None:
    try:
        with engine.file_lock(_usage_file().with_suffix(".lock")):
            data = _load_usage_disk()
            data[entry_key] = entry
            cutoff = time.time() - 14 * 86400
            data = {k: v for k, v in data.items() if isinstance(v, dict) and v.get("at", 0) >= cutoff}
            engine._write_atomic(_usage_file(), json.dumps(data, ensure_ascii=False).encode("utf-8"))
    except OSError:
        pass


def cached_usage(key: str) -> dict | None:
    """The last usage read for this account (rows, plan, when, error), with no request."""
    entry_key = _identity_key(key)
    with _usage_lock:
        entry = _usage_mem.get(entry_key)
    if entry is None:
        entry = _load_usage_disk().get(entry_key)
    return entry if isinstance(entry, dict) else None


def fetch_usage(key: str, *, force: bool = False) -> dict:
    """{"rows": [(label, used_pct, reset_iso)], "at", "error", "login_issue", "limited"}. One request
    to chatgpt.com at most every USAGE_MIN_SECONDS per account (a click on Refresh: once a minute),
    and further apart after errors."""
    import usage

    entry_key = _identity_key(key)
    now = time.time()
    previous = cached_usage(key) or {}
    gap = 60.0 if force else USAGE_MIN_SECONDS
    if previous.get("error") and not force:
        gap = max(gap, min(_BACKOFF_MAX, _BACKOFF_BASE * (2 ** max(0, int(previous.get("fails", 1)) - 1))))
    if previous and now - float(previous.get("tried", previous.get("at", 0)) or 0) < gap:
        return previous
    if not identity(home_of(key))["signed_in"]:
        entry = {"rows": [], "at": 0, "tried": now, "error": "signed out", "login_issue": "Signed out", "fails": 0}
    else:
        res = usage._fetch_codex(key, home_of(key).parent)
        if res.ok:
            entry = {"rows": [list(r) for r in res.rows], "at": now, "tried": now, "error": "",
                     "login_issue": "", "limited": bool(res.rate_limited), "fails": 0}
        else:
            entry = dict(previous)                           # keep the last good numbers on screen
            entry.update(tried=now, error=res.error or "error", login_issue=res.login_issue,
                         fails=int(previous.get("fails", 0)) + 1)
            entry.setdefault("rows", [])
            entry.setdefault("at", 0)
    with _usage_lock:
        _usage_mem[entry_key] = entry
    _save_usage_disk(entry_key, entry)
    return entry


def left_pct(entry: dict | None) -> float | None:
    """What is left of the tighter window, in percent; None when nothing was read."""
    rows = (entry or {}).get("rows") or []
    used = [float(r[1]) for r in rows if len(r) >= 2]
    return None if not used else max(0.0, 100.0 - max(used))
