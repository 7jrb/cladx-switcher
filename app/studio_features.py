# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Studio features beyond switching: autopilot, project binding, work modes, Desktop setup sync,
search inside conversations, settings backup and the PIN lock. Logic only (no widgets), so every
piece is testable without a window; the UI lives in studio_extras.py.

Everything here stays on this machine. Nothing reads or copies sign-in material: the setup sync
touches claude_desktop_config.json (MCP servers) and the Desktop extensions only, and the backup
holds names, colours, notes and preferences, never a token.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import time
from pathlib import Path

import engine
import studio_core
from i18n import tr

# --- autopilot -------------------------------------------------------------- #
AUTOPILOT_MODES = ("off", "ask", "auto")
DEFAULT_AUTOPILOT = "ask"
COUNTDOWNS = (5, 10, 20)
DEFAULT_COUNTDOWN = 10
ALERT_LEVELS = (80, 85, 90, 95)
DEFAULT_ALERT = 90
_TARGET_CEILING = 90.0          # never move work onto an account that is itself almost full


def autopilot_mode() -> str:
    value = studio_core.get_studio_pref("autopilot", DEFAULT_AUTOPILOT)
    return value if value in AUTOPILOT_MODES else DEFAULT_AUTOPILOT


def autopilot_countdown() -> int:
    value = studio_core.get_studio_pref("autopilot_countdown", DEFAULT_COUNTDOWN)
    return value if value in COUNTDOWNS else DEFAULT_COUNTDOWN


def alert_level() -> int:
    value = studio_core.get_studio_pref("alert_pct", DEFAULT_ALERT)
    return value if value in ALERT_LEVELS else DEFAULT_ALERT


def relay_detail() -> str:
    value = studio_core.get_studio_pref("relay_detail", studio_core.DEFAULT_RELAY_DETAIL)
    return value if value in studio_core.RELAY_DETAILS else studio_core.DEFAULT_RELAY_DETAIL


def choose_relay_target(snapshots, source_key: str, cwd: str = "", *, ready=None):
    """Where a stopped session should continue: the account bound to its project when that one
    has room, else the best other account. Only accounts whose Code tab was opened once qualify,
    and never one whose sign-in was refused: the session would stop there on a sign-in page.
    """
    ready = ready or studio_core.relay_target_ready
    options = []
    for snap in snapshots:
        if snap.key == source_key or not snap.signed_in or not ready(snap) or studio_core.plan_inactive(snap):
            continue
        if getattr(snap, "login_issue", ""):
            continue
        worst, _, _ = studio_core.account_bottleneck(snap)
        if worst >= _TARGET_CEILING:
            continue
        options.append(snap)
    if not options:
        return None
    bound = project_account(cwd) if cwd else ""
    for snap in options:
        if bound and snap.key == bound:
            return snap
    return studio_core.pick_best_account(options) or options[0]


# --- card order: the account to use first comes first ------------------------ #
ORDER_PREF = "use_first_order"
_FULL = 95.0            # an account this used is "full" (studio_ui uses the same line)
_WEEK_LOW = 80.0        # this much of the week gone, the week is what limits it (the "ready" line of
                        # studio_quick.today_summary): its unused 5 hours are not really lost at the reset


def _reset_secs(iso: str, now: float | None) -> float | None:
    import usage

    return usage._reset_seconds(iso, now=now) if iso else None


# What is about to be lost comes first, weighed by how much of it there is: a plan that stops in
# two days with most of its week left is worth using now; the same plan with 1% left is not.
SUB_SOON_HOURS = 7 * 24     # a plan that stops within a week (a trial, a cancelled plan, your own date)
WEEK_SOON_HOURS = 48        # a weekly window that renews within two days
WORTH_PCT = 10.0            # less left than this is not worth rushing for: no priority for it


def _hours_until(when: float, now: float | None) -> float | None:
    left = float(when) - (time.time() if now is None else now)
    return left / 3600.0 if left > 0 else None


def week_left(snap) -> float:
    """How much of the week is still there (%): what a plan that stops soon can still give.
    Without a weekly reading, the tighter of the windows it has."""
    week = next((float(p) for lbl, p, _ in snap.rows if lbl == "7d"), None)
    if week is None:
        week = max((float(p) for _, p, _ in snap.rows), default=100.0)
    return max(0.0, 100.0 - week)


def loss_risk(snap, now: float | None = None) -> tuple[int, float]:
    """(kind, weight) of quota about to be lost unused: kind 0 the plan stops soon, 1 the week renews
    soon, 2 nothing urgent. weight = the % left × how close the deadline is (0..100, higher first).
    An account with less than WORTH_PCT left, or one that cannot be used this minute, is never urgent."""
    if not snap.signed_in or not snap.rows:
        return 2, 0.0
    if max(float(p) for _, p, _ in snap.rows) >= _FULL:
        return 2, 0.0                       # nothing to use right now; it comes back up once it renews
    left = week_left(snap)
    if left < WORTH_PCT:
        return 2, 0.0
    ends = float(getattr(snap, "sub_ends", 0.0) or 0.0)
    if ends and not getattr(snap, "sub_renews", False):
        hours = _hours_until(ends, now)
        if hours is not None and hours <= SUB_SOON_HOURS:
            return 0, left * max(0.05, 1.0 - hours / SUB_SOON_HOURS)
    iso = next((iso for lbl, _p, iso in snap.rows if lbl == "7d"), "")
    secs = _reset_secs(iso, now)
    if secs is not None and 0 < secs <= WEEK_SOON_HOURS * 3600:
        return 1, left * max(0.05, 1.0 - secs / (WEEK_SOON_HOURS * 3600))
    return 2, 0.0


def card_rank(snap, now: float | None = None) -> tuple:
    """Sort key for one account card ("use it first" on top):

    0. its plan stops within a week (a trial, a cancelled plan, your own end date) and a good part
       of its week is still there: the more there is and the closer the end, the higher;
    1. its weekly window renews within two days with a good part unused: same weighing;
    2. room left: the window that renews soonest with unused quota first, since that quota is
       lost at the reset if nobody uses it; a window not started yet loses nothing, so it waits;
    3. room in the 5 hours but most of the week used (the week, not the reset, limits it);
    4. full: the one that comes back first;
    5. signed out, or no usage read yet.

    A plan about to stop with almost nothing left (1%) gets no priority: it is ranked like any other
    account by what it has, so it does not push a useful one down.
    """
    if not snap.signed_in or not snap.rows:
        return (5, 0.0, 0.0)
    kind, weight = loss_risk(snap, now)
    if kind < 2:
        return (kind, -weight, 0.0)
    worst = max(float(p) for _, p, _ in snap.rows)
    if worst >= _FULL:
        back = [s for lbl, p, iso in snap.rows if float(p) >= _FULL and (s := _reset_secs(iso, now)) is not None]
        return (4, max(back) if back else float("inf"), worst)
    week = next((float(p) for lbl, p, _ in snap.rows if lbl == "7d"), 0.0)
    if week >= _WEEK_LOW:
        return (3, worst, 0.0)
    started = [s for lbl, p, iso in snap.rows if float(p) > 0 and (s := _reset_secs(iso, now)) is not None and s > 0]
    return (2, min(started) if started else float("inf"), worst)


def priority_reason(snap, now: float | None = None) -> str:
    """Why this account sits near the top, in a few words for its card; "" when nothing is urgent."""
    from i18n import tr

    kind, _ = loss_risk(snap, now)
    if kind == 0:
        return tr('استخدمه قبل انتهاء الاشتراك: باقٍ %{0:.0f}', week_left(snap))
    if kind == 1:
        return tr('الأسبوعي يتجدد قريباً: باقٍ %{0:.0f} غير مستخدم', week_left(snap))
    return ""


def use_first_order(snapshots, now: float | None = None, *, sink_inactive: bool = True) -> list:
    """The accounts in the order to use them (card_rank); ties keep their usual order. An ended or
    free account (studio_core.plan_inactive) goes after every other one unless `sink_inactive` is off."""
    return sorted(snapshots, key=lambda s: (sink_inactive and bool(studio_core.plan_inactive(s, now)),
                                            card_rank(s, now)))


# --- ended and free accounts: where their cards go --------------------------- #
INACTIVE_PREF = "inactive_accounts"
INACTIVE_MODES = ("bottom", "hidden", "normal")
DEFAULT_INACTIVE = "bottom"


def inactive_mode() -> str:
    """"bottom": their cards after the others, dimmed; "hidden": not shown (a line brings them back);
    "normal": like any account. Only the cards change: sessions, tokens and history stay."""
    value = studio_core.get_studio_pref(INACTIVE_PREF, DEFAULT_INACTIVE)
    return value if value in INACTIVE_MODES else DEFAULT_INACTIVE


def arrange_cards(snapshots, *, smart: bool = True, mode: str | None = None,
                  now: float | None = None) -> tuple[list, list]:
    """(shown, hidden) cards: the use-first order when `smart`, else the usual one; ended and free
    accounts after the rest unless `mode` is "normal", and in `hidden` when it is "hidden"."""
    mode = mode if mode in INACTIVE_MODES else inactive_mode()
    sink = mode != "normal"
    snaps = list(snapshots)
    if smart:
        snaps = use_first_order(snaps, now, sink_inactive=sink)
    elif sink:
        snaps.sort(key=lambda s: bool(studio_core.plan_inactive(s, now)))      # stable: the rest keep their place
    if mode != "hidden":
        return snaps, []
    shown = [s for s in snaps if not studio_core.plan_inactive(s, now)]
    return shown, [s for s in snaps if studio_core.plan_inactive(s, now)]


def latest_session(sessions):
    """The Code session touched most recently (the one the user was working on)."""
    live = [s for s in sessions if not getattr(s, "is_archived", False)]
    return max(live, key=lambda s: float(s.sort_ts or 0), default=None)


def window_sessions(sessions, runs: dict, source_key: str, run_key: str) -> list[tuple[object, bool]]:
    """(session, answering now) for one account's Claude window, the one it shows first: Claude Desktop
    stamps a session the moment its owner goes to it. The rest (all of them when none has a stamp):
    answering right now, then open in that account, then the newest. `runs` is
    studio_core.running_sessions(); `run_key` the account's key there (MAIN_KEY for the main one)."""
    def where(sess) -> tuple[bool, bool]:
        mine = [r for r in runs.get(sess.cli_session_id, ()) if r.key == run_key]
        return any(r.busy for r in mine), bool(mine)

    own = [s for s in sessions if s.source_key == source_key]
    front = max((s for s in own if s.focused_at), key=lambda s: s.focused_at, default=None)
    ranked = sorted(own, key=lambda s: (s is not front, *(not x for x in where(s)), -float(s.sort_ts or 0)))
    return [(s, where(s)[0]) for s in ranked]


RECENT_ACTIVITY = 10            # sessions the "recent activity" button lists
RECENT_MORE = 12                # behind each "show more" in that list
RECENT_ACTIVITY_MAX = 46        # 10 + three "show more" of 12; the relay window lists every session


def recent_activity(sessions, runs: dict, limit: int = RECENT_ACTIVITY) -> list[tuple[object, str]]:
    """(session, "busy" | "open" | "") for the Code sessions worked on last, newest first, so you
    find what you were doing and where. `runs` is studio_core.running_sessions()."""
    def state(sess) -> str:
        here = runs.get(sess.cli_session_id, ())
        return "busy" if any(r.busy for r in here) else ("open" if here else "")

    live = [s for s in sessions if s.cli_session_id and not getattr(s, "is_archived", False)]
    live.sort(key=lambda s: float(s.sort_ts or 0), reverse=True)
    return [(s, state(s)) for s in live[:limit]]


RECENT_FOLDERS = 8           # project folders in the recent activity menu, newest first
_SCRATCH = re.compile(r"^scratch-\d{4}-\d{2}-\d{2}-", re.I)   # Claude's own folder for a chat with no project


def _folder_key(cwd: str) -> str:
    """The folder a session works in, for grouping; "" for none, or for Claude's scratch folders and
    the warm-up's own, which are no project of yours."""
    import ntpath

    clean = ntpath.normpath(str(cwd or "").strip()).rstrip("\\/") if cwd else ""
    parts = clean.casefold().replace("\\", "/").split("/")
    if not clean or _SCRATCH.match(ntpath.basename(clean)) or "warmup" in parts:
        return ""
    return clean.casefold()


def recent_by_folder(sessions, runs: dict, limit: int | None = RECENT_FOLDERS, *,
                     include_loose: bool = False) -> list[tuple[str, str, list]]:
    """(folder name, folder path, [(session, state), ...]) per project folder, the folder worked in
    last first; in each, the newest session first. One conversation open in two accounts (moved,
    or the shared library) counts once: where it is answering, else where it is open, else the
    newest copy, so a folder never shows the same work twice. Sessions with no folder are left out,
    unless `include_loose` (then they are one group with name and path ""). `limit` None: all."""
    import ntpath

    def state(sess) -> str:
        here = runs.get(sess.cli_session_id, ())
        return "busy" if any(r.busy for r in here) else ("open" if here else "")

    def mine(sess, st) -> bool:                      # this account is where the conversation runs
        return any(r.key == sess.source_key for r in runs.get(sess.cli_session_id, ())) if st else True

    best: dict[str, tuple] = {}
    for sess in sessions:
        if not sess.cli_session_id or getattr(sess, "is_archived", False):
            continue
        if not include_loose and not _folder_key(sess.cwd):
            continue
        st = state(sess)
        rank = (st == "busy" and mine(sess, st), bool(st) and mine(sess, st), float(sess.sort_ts or 0))
        have = best.get(sess.cli_session_id)
        if have is None or rank > have[0]:
            best[sess.cli_session_id] = (rank, sess, st)
    folders: dict[str, list] = {}
    paths: dict[str, str] = {}
    for _rank, sess, st in best.values():
        key = _folder_key(sess.cwd)
        folders.setdefault(key, []).append((sess, st))
        paths.setdefault(key, str(sess.cwd) if key else "")
    out = []
    for key, items in folders.items():
        items.sort(key=lambda pair: (pair[1] != "busy", -float(pair[0].sort_ts or 0)))
        path = paths[key]
        out.append(((ntpath.basename(ntpath.normpath(path)) or path) if path else "", path, items))
    out.sort(key=lambda f: max(float(x.sort_ts or 0) for x, _ in f[2]), reverse=True)
    return out if limit is None else out[:limit]


# --- the history menu, as the owner sets it up ----------------------------------------------------- #
HISTORY_PREF = "history_menu"
HISTORY_DEFAULTS = {"folders": 8, "per_folder": 8, "sort": "recent", "loose": False,
                    "pinned": [], "hidden": [], "tidy_keep": 5}
HISTORY_FOLDER_CHOICES = (5, 8, 12, 0)          # 0: every folder
HISTORY_PER_FOLDER_CHOICES = (5, 8, 15, 0)      # 0: every session
TIDY_KEEP_CHOICES = (3, 5, 10)


def history_prefs() -> dict:
    """The history menu's settings: how many folders and sessions it lists, their order, the folders
    pinned to the top and the ones hidden, and how many sessions a tidy keeps in each project."""
    saved = studio_core.get_studio_pref(HISTORY_PREF, {}) or {}
    out = dict(HISTORY_DEFAULTS)
    if isinstance(saved, dict):
        for k, default in HISTORY_DEFAULTS.items():
            v = saved.get(k, default)
            if isinstance(default, list):
                out[k] = [str(x) for x in v] if isinstance(v, list) else []
            elif isinstance(default, bool):
                out[k] = bool(v)
            elif isinstance(default, int):
                out[k] = int(v) if isinstance(v, (int, float)) and v >= 0 else default
            else:
                out[k] = v if v in ("recent", "name") else default
    return out


def set_history_pref(name: str, value) -> None:
    prefs = history_prefs()
    prefs[name] = value
    studio_core.set_studio_pref(HISTORY_PREF, prefs)


def folder_key(path: str) -> str:
    """The key a folder is pinned or hidden by ("" for sessions with no folder)."""
    return _folder_key(path)


def toggle_folder(which: str, path: str) -> bool:
    """Pin or unpin (which="pinned"), or hide or show again (which="hidden"), one folder. True when
    the folder is in that list afterwards."""
    key = folder_key(path)
    items = [k for k in history_prefs()[which] if k != key]
    now_in = len(items) == len(history_prefs()[which])
    if now_in:
        items.append(key)
    set_history_pref(which, items)
    return now_in


def arrange_folders(folders: list, prefs: dict | None = None) -> tuple[list, list]:
    """(shown, hidden) folders of recent_by_folder for the history menu: hidden ones apart, pinned
    first in the order they were pinned, the rest by last use or by name, at most prefs["folders"]
    besides the pinned ones (0: all)."""
    prefs = prefs or history_prefs()
    hidden_keys, pinned_keys = set(prefs["hidden"]), list(prefs["pinned"])
    hidden = [f for f in folders if folder_key(f[1]) in hidden_keys]
    rest = [f for f in folders if folder_key(f[1]) not in hidden_keys]
    pinned = sorted((f for f in rest if folder_key(f[1]) in pinned_keys), key=lambda f: pinned_keys.index(folder_key(f[1])))
    others = [f for f in rest if folder_key(f[1]) not in pinned_keys]
    if prefs["sort"] == "name":
        others.sort(key=lambda f: (not f[0], f[0].casefold()))
    if prefs["folders"]:
        others = others[:prefs["folders"]]
    return pinned + others, hidden


def since_text(ts: float, now: float | None = None) -> str:
    """How long ago, to the minute: "now", "5 min ago", "1 h 23 min ago", "yesterday 22:40",
    "4 days ago" (the exact date and time are in the item's tooltip)."""
    if not ts:
        return ""
    secs = max(0.0, (time.time() if now is None else now) - float(ts))
    if secs < 60:
        return tr('الآن')
    if secs < 3600:
        return tr('قبل {0} د', int(secs // 60))
    if secs < 86400:
        hours, mins = divmod(int(secs // 60), 60)
        return tr('قبل {0} س {1} د', hours, mins) if mins else tr('قبل {0} س', hours)
    days = int(secs // 86400)
    if days == 1:
        return tr('أمس {0}', time.strftime("%H:%M", time.localtime(float(ts))))
    return tr('قبل {0} يوم', days)

# --- project -> account ----------------------------------------------------- #
def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(str(path))).rstrip("\\/") if path else ""


def project_bindings() -> dict[str, str]:
    node = studio_core.load_studio_meta().get("project_accounts")
    return {p: k for p, k in node.items() if isinstance(k, str)} if isinstance(node, dict) else {}


def project_account(cwd: str) -> str:
    """Account bound to `cwd` or to the closest folder above it ("" when none)."""
    target = _norm(cwd)
    if not target:
        return ""
    best, best_len = "", -1
    for path, key in project_bindings().items():
        root = _norm(path)
        if (target == root or target.startswith(root + os.sep)) and len(root) > best_len:
            best, best_len = key, len(root)
    return best


def bind_project(cwd: str, key: str) -> None:
    path = _norm(cwd)
    if not path:
        raise ValueError("empty project path")

    def _apply(meta: dict) -> None:
        node = meta.get("project_accounts")
        if not isinstance(node, dict):
            node = meta["project_accounts"] = {}
        for old in [p for p in node if _norm(p) == path]:
            del node[old]
        node[path] = key

    studio_core._mutate_studio_meta(_apply)


def unbind_project(cwd: str) -> None:
    path = _norm(cwd)

    def _apply(meta: dict) -> None:
        node = meta.get("project_accounts")
        if isinstance(node, dict):
            for old in [p for p in node if _norm(p) == path]:
                del node[old]

    studio_core._mutate_studio_meta(_apply)


# --- work modes ------------------------------------------------------------- #
def work_modes() -> dict[str, list[str]]:
    node = studio_core.load_studio_meta().get("work_modes")
    if not isinstance(node, dict):
        return {}
    return {n: [k for k in keys if isinstance(k, str)] for n, keys in node.items() if isinstance(keys, list)}


def save_work_mode(name: str, keys: list[str]) -> str:
    clean = " ".join(str(name).split())[:30]
    if not clean or not keys:
        raise ValueError("a work mode needs a name and at least one account")

    def _apply(meta: dict) -> None:
        node = meta.get("work_modes")
        if not isinstance(node, dict):
            node = meta["work_modes"] = {}
        node[clean] = list(dict.fromkeys(keys))

    studio_core._mutate_studio_meta(_apply)
    return clean


def delete_work_mode(name: str) -> None:
    def _apply(meta: dict) -> None:
        node = meta.get("work_modes")
        if isinstance(node, dict):
            node.pop(name, None)

    studio_core._mutate_studio_meta(_apply)


def launch_work_mode(name: str, existing: set[str], opener) -> list[str]:
    """Open every account of the mode that still exists; returns the keys opened."""
    keys = [k for k in work_modes().get(name, []) if k in existing]
    for key in keys:
        opener(key)
    return keys


# --- Desktop setup sync ----------------------------------------------------- #
_CONFIG = "claude_desktop_config.json"
_EXT_DIR = "Claude Extensions"
_EXT_SETTINGS = "Claude Extensions Settings"
_EXT_INDEX = "extensions-installations.json"


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    engine._write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def desktop_setup(userdata_dir: Path | None) -> dict[str, list[str]]:
    """Names of the MCP servers and Desktop extensions an account has (names only)."""
    if userdata_dir is None or not Path(userdata_dir).is_dir():
        return {"mcp": [], "extensions": []}
    ud = Path(userdata_dir)
    servers = _read_json(ud / _CONFIG).get("mcpServers")
    exts = _read_json(ud / _EXT_INDEX).get("extensions")
    return {"mcp": sorted(servers) if isinstance(servers, dict) else [],
            "extensions": sorted(exts) if isinstance(exts, dict) else []}


def sync_desktop_setup(source_dir: Path, target_dir: Path) -> dict[str, list[str]]:
    """Add the source account's MCP servers and Desktop extensions to the target account.

    Add-only: whatever the target already has stays as it is (same name = the target's own copy
    wins). The target's config is backed up first. The target account must be closed, or Claude
    would write its old config back on exit.
    """
    source_dir, target_dir = Path(source_dir), Path(target_dir)
    added: dict[str, list[str]] = {"mcp": [], "extensions": []}
    if source_dir == target_dir or not source_dir.is_dir() or not target_dir.is_dir():
        return added

    src_servers = _read_json(source_dir / _CONFIG).get("mcpServers")
    if isinstance(src_servers, dict) and src_servers:
        cfg_path = target_dir / _CONFIG
        cfg = _read_json(cfg_path)
        servers = cfg.get("mcpServers") if isinstance(cfg.get("mcpServers"), dict) else {}
        new = {n: v for n, v in src_servers.items() if n not in servers}
        if new:
            if cfg_path.is_file():
                shutil.copy2(cfg_path, cfg_path.with_name(_CONFIG + ".cladx-bak"))
            cfg["mcpServers"] = {**servers, **new}
            _write_json(cfg_path, cfg)
            added["mcp"] = sorted(new)

    src_exts = _read_json(source_dir / _EXT_INDEX).get("extensions")
    if isinstance(src_exts, dict) and src_exts:
        idx_path = target_dir / _EXT_INDEX
        idx = _read_json(idx_path)
        exts = idx.get("extensions") if isinstance(idx.get("extensions"), dict) else {}
        for ext_id, entry in src_exts.items():
            if ext_id in exts:
                continue
            folder = source_dir / _EXT_DIR / ext_id
            if folder.is_dir() and not (target_dir / _EXT_DIR / ext_id).exists():
                shutil.copytree(folder, target_dir / _EXT_DIR / ext_id)
            settings = source_dir / _EXT_SETTINGS / f"{ext_id}.json"
            if settings.is_file() and not (target_dir / _EXT_SETTINGS / settings.name).exists():
                (target_dir / _EXT_SETTINGS).mkdir(parents=True, exist_ok=True)
                shutil.copy2(settings, target_dir / _EXT_SETTINGS / settings.name)
            exts[ext_id] = entry
            added["extensions"].append(ext_id)
        if added["extensions"]:
            idx["extensions"] = exts
            _write_json(idx_path, idx)
    return added


# --- search inside conversations -------------------------------------------- #
_CHUNK = 4 << 20


def _snippet(raw: bytes, at: int, size: int) -> str:
    text = raw[max(0, at - 90): at + size + 90].decode("utf-8", "replace")
    text = text.replace("\\n", " ").replace("\\\"", '"')
    return " ".join(text.split())[:200]


def search_file(path: Path, needle: str, *, cancel=None) -> str:
    """First place `needle` appears in a transcript (case-insensitive for Latin letters), as a
    short snippet; "" when it does not. Reads in chunks so a 1 GB file never sits in memory."""
    want = needle.strip().lower().encode("utf-8")
    if not want:
        return ""
    tail = b""
    try:
        with open(path, "rb") as fh:
            while True:
                if cancel is not None and cancel():
                    return ""
                block = fh.read(_CHUNK)
                if not block:
                    return ""
                buf = tail + block
                at = buf.lower().find(want)
                if at >= 0:
                    return _snippet(buf, at, len(want))
                tail = buf[-(len(want) + 200):]
    except OSError:
        return ""


def search_sessions(sessions, query: str, *, deep: bool = False, progress=None, cancel=None):
    """[(session, snippet)] for sessions matching `query`: title / project / account always, and
    with `deep` the whole conversation too (every account, since transcripts are shared)."""
    needle = query.strip().casefold()
    if not needle:
        return []
    found = []
    total = len(sessions)
    for n, sess in enumerate(sessions, 1):
        if cancel is not None and cancel():
            break
        hay = f"{sess.title} {sess.cwd} {sess.source_name}".casefold()
        if needle in hay:
            found.append((sess, ""))
        elif deep:
            path = studio_core.find_cli_jsonl_path(sess.cli_session_id, sess.cwd)
            snippet = search_file(path, query, cancel=cancel) if path else ""
            if snippet:
                found.append((sess, snippet))
        if progress is not None:
            progress(n, total)
    return found


# --- settings backup --------------------------------------------------------- #
_BACKUP_BUCKETS = ("aliases", "colors", "badges", "notes", "plans", "work_modes", "project_accounts", "prefs")
# never in a backup: the PIN, and this PC's own run records (another PC's warm-up claims would
# otherwise mark tonight's slots as already done here)
_PRIVATE_PREFS = ("pin", "warmup_last", "update_last_check")


def export_settings(path: Path) -> int:
    """Write names, colours, notes, work modes, project bindings and preferences (never sign-in
    data, never the PIN) to `path`; returns how many groups were written."""
    meta = studio_core.load_studio_meta()
    out = {}
    for bucket in _BACKUP_BUCKETS:
        node = meta.get(bucket)
        if isinstance(node, dict) and node:
            out[bucket] = {k: v for k, v in node.items() if not (bucket == "prefs" and k in _PRIVATE_PREFS)}
    payload = {"app": studio_core.APP_NAME, "kind": "settings-backup", "version": 1,
               "created": time.strftime("%Y-%m-%d %H:%M"), "data": out}
    _write_json(Path(path), payload)
    return len(out)


def import_settings(path: Path) -> int:
    """Merge a backup into the current settings (the backup wins per entry); returns groups read."""
    payload = _read_json(Path(path))
    data = payload.get("data") if payload.get("kind") == "settings-backup" else None
    if not isinstance(data, dict):
        raise ValueError("not a Cladx Switcher settings backup")
    groups = {b: v for b, v in data.items() if b in _BACKUP_BUCKETS and isinstance(v, dict)}

    def _apply(meta: dict) -> None:
        for bucket, values in groups.items():
            node = meta.get(bucket)
            if not isinstance(node, dict):
                node = meta[bucket] = {}
            node.update({k: v for k, v in values.items() if not (bucket == "prefs" and k in _PRIVATE_PREFS)})

    studio_core._mutate_studio_meta(_apply)
    return len(groups)


# --- PIN lock ----------------------------------------------------------------- #
_PIN_ROUNDS = 200_000


def _pin_hash(pin: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, _PIN_ROUNDS)


def valid_pin(pin: str) -> bool:
    return pin.isdigit() and 4 <= len(pin) <= 8


def set_pin(pin: str) -> None:
    if not valid_pin(pin):
        raise ValueError("the PIN must be 4 to 8 digits")
    salt = os.urandom(16)
    studio_core.set_studio_pref("pin", {"salt": salt.hex(), "hash": _pin_hash(pin, salt).hex()})


def clear_pin() -> None:
    studio_core.set_studio_pref("pin", None)


def pin_enabled() -> bool:
    node = studio_core.get_studio_pref("pin", None)
    return isinstance(node, dict) and bool(node.get("hash"))


def check_pin(pin: str) -> bool:
    node = studio_core.get_studio_pref("pin", None)
    if not isinstance(node, dict):
        return True
    try:
        salt = bytes.fromhex(node["salt"])
        want = bytes.fromhex(node["hash"])
    except (KeyError, ValueError, TypeError):
        return False
    return hmac.compare_digest(_pin_hash(pin, salt), want)
