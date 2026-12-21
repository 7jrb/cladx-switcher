# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Shared session library: every Claude Code session shows in every account.

A Code-tab session is two things on disk:

    the conversation   ~/.claude/projects/<project>/<cliSessionId>.jsonl   one folder for ALL accounts
    its list entry     <profile>/claude-code-sessions/<account>/<org>/local_<id>.json   one per account

So putting a session in another account's list only needs its small entry file; the conversation
is already there and nothing is sent anywhere (no tokens). `sync()` does that for every account,
and keeps the copies current:

  * Added: an account that lacks a session gets a copy of the newest entry. The same file name
    (`local_<id>.json`, the app's own sessionId) groups the copies of one session.
  * Refreshed: after a session continues in one account, the other copies are rewritten from the
    newest one, so opening it elsewhere resumes the same conversation instead of forking an old
    point of it. Only while that account's Claude Desktop is closed (it keeps its list in memory)
    and only when the session is not in use right now.
  * Waiting: a session in use right now is neither copied nor rewritten until it stops.
  * Left alone: archived sessions are not spread; a copy the user deleted or archived in an
    account is never brought back; compact relays (summaries made for one account) stay where
    they are; Main is read, never written (it stays the untouched original sign-in).

"In use" means its conversation file changed in the last IN_USE_SECONDS; the account that wrote
last is named. Claude Desktop cannot be stopped from opening it in a second account, so this is a
warning in the session list, and the sync never rewrites a session that is in use.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import engine
import session_format
import studio_core

PREF = "shared_sessions"
META_KEY = "shared_sessions"
IN_USE_SECONDS = 120
COMPACT_SUFFIX = " (خفيف)"     # the title studio_core gives a compact relay (same test as list_code_sessions)
# fields that belong to the account that holds the copy, never overwritten by a refresh
_LOCAL_FIELDS = ("isArchived", "archiveSetAtMs", "lastFocusedAt")
# fields tied to the account the entry was made in (its remote MCP servers and connectors, its bridge
# session): a copy in another account never carries them, the way a move leaves them out too
# (studio_core.prewrite_entry); each account keeps its own on a refresh
_ACCOUNT_FIELDS = tuple(studio_core._STALE_ENTRY_KEYS)


def enabled() -> bool:
    return bool(studio_core.get_studio_pref(PREF, False))


def set_enabled(on: bool) -> None:
    studio_core.set_studio_pref(PREF, bool(on))


@dataclass
class Copy:
    key: str                 # account key
    name: str                # account display name
    path: Path               # its local_<id>.json
    data: dict
    running: bool

    @property
    def activity(self) -> float:
        return _ts(self.data.get("lastActivityAt") or self.data.get("createdAt"))


@dataclass
class SyncResult:
    added: list[tuple[str, str]] = field(default_factory=list)       # (session title, account name)
    refreshed: list[tuple[str, str]] = field(default_factory=list)
    not_ready: list[str] = field(default_factory=list)                # accounts without a Code tab yet
    in_use: dict[str, str] = field(default_factory=dict)             # sessionId -> account name

    @property
    def changed(self) -> bool:
        return bool(self.added or self.refreshed)


def _ts(raw: object) -> float:
    _, ts = studio_core.format_session_timestamp(raw)
    return ts


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write(path: Path, data: dict) -> None:
    engine._write_atomic(path, json.dumps(data, ensure_ascii=False).encode("utf-8"))


def account_session_dir(snap: studio_core.AccountSnapshot) -> Path | None:
    """The folder this account's Code tab lists sessions from, or None before it was opened once."""
    dirs = studio_core._session_org_dirs(snap.userdata_dir)
    cfg = _read(snap.userdata_dir / "config.json") if snap.userdata_dir else None
    acct = str((cfg or {}).get("lastKnownAccountUuid") or "")
    if acct:
        dirs = [d for d in dirs if d[0] == acct]
    return dirs[0][2] if dirs else None


def _is_compact(data: dict, relays: dict) -> bool:
    cli = str(data.get("cliSessionId") or "")
    title = str(data.get("title") or data.get("customTitle") or "")
    return (bool(data.get("compactSourceCliId")) or (bool(cli) and isinstance(relays.get(cli), dict))
            or title.endswith(COMPACT_SUFFIX))


def _removed_here(folder: Path, filename: str, data: dict) -> bool:
    """The user deleted or archived this session in that account (Claude leaves these markers)."""
    sess_id = filename.removeprefix("local_").removesuffix(".json")
    cli = str(data.get("cliSessionId") or "")
    try:
        for item in folder.iterdir():
            if item.name.startswith("deleted_") and ((sess_id and sess_id in item.name) or (cli and cli in item.name)):
                return True
    except OSError:
        return True
    idx = _read(folder / "archived-sessions.idx") or {}
    archived = idx.get("archived")
    return isinstance(archived, list) and Path(filename).stem in archived


def _in_use(data: dict, now: float) -> bool:
    jsonl = studio_core.find_cli_jsonl_path(str(data.get("cliSessionId") or ""), str(data.get("cwd") or ""))
    try:
        return jsonl is not None and now - jsonl.stat().st_mtime < IN_USE_SECONDS
    except OSError:
        return False


def collect(snapshots: list[studio_core.AccountSnapshot] | None = None) -> dict[str, list[Copy]]:
    """Every session entry on this PC, grouped by its file name (one group = one session)."""
    snaps = snapshots if snapshots is not None else studio_core.list_account_snapshots(
        fetch_usage=False, use_disk_cache=False)
    relays = studio_core.load_studio_meta().get("compact_relays", {})
    relays = relays if isinstance(relays, dict) else {}
    groups: dict[str, list[Copy]] = {}
    for snap in snaps:
        for _, _, folder in studio_core._session_org_dirs(snap.userdata_dir):
            for f in folder.glob("local_*.json"):
                data = _read(f)
                if data is None or _is_compact(data, relays):
                    continue
                groups.setdefault(f.name, []).append(Copy(snap.key, snap.display_name, f, data, bool(snap.running)))
    return groups


def who_uses(groups: dict[str, list[Copy]] | None = None, now: float | None = None) -> dict[str, str]:
    """sessionId file name -> name of the account that is using it right now."""
    now = time.time() if now is None else now
    out: dict[str, str] = {}
    for name, copies in (collect() if groups is None else groups).items():
        newest = max(copies, key=lambda c: c.activity)
        if _in_use(newest.data, now):
            out[name] = newest.name
    return out


def sync(snapshots: list[studio_core.AccountSnapshot] | None = None, *, now: float | None = None) -> SyncResult:
    """Bring every account's session list up to date with the others. Safe to run often."""
    now = time.time() if now is None else now
    if not session_format.writable():
        return SyncResult()                      # Claude was updated: nothing is written until its files are known
    snaps = snapshots if snapshots is not None else studio_core.list_account_snapshots(
        fetch_usage=False, use_disk_cache=False)
    result = SyncResult()
    targets: list[tuple[studio_core.AccountSnapshot, Path]] = []
    for snap in snaps:
        if snap.is_main or snap.userdata_dir is None:
            continue
        folder = account_session_dir(snap)
        if folder is None:
            result.not_ready.append(snap.display_name)
        else:
            targets.append((snap, folder))

    meta = studio_core.load_studio_meta().get(META_KEY, {})
    given = meta.get("given", {}) if isinstance(meta, dict) else {}
    given = {k: set(v) for k, v in given.items() if isinstance(v, list)} if isinstance(given, dict) else {}
    newly_given: dict[str, set[str]] = {}

    for filename, copies in collect(snaps).items():
        newest = max(copies, key=lambda c: c.activity)
        title = str(newest.data.get("title") or newest.data.get("customTitle") or filename)
        busy = _in_use(newest.data, now)
        if busy:
            result.in_use[filename] = newest.name
        holders = {c.key for c in copies}

        if busy:                         # spread it once it stops: a 2nd account opening it now would fork it
            continue
        if newest.data.get("isArchived") is not True:
            for snap, folder in targets:
                if snap.key in holders or filename in given.get(snap.key, set()):
                    continue                     # has it, or had it and the user removed it there
                if _removed_here(folder, filename, newest.data):
                    continue
                dest = folder / filename
                if dest.exists():
                    continue
                data = session_format.portable(newest.data)
                data["isArchived"] = False
                data.pop("archiveSetAtMs", None)
                for k in _ACCOUNT_FIELDS:
                    data.pop(k, None)
                _write(dest, data)
                newly_given.setdefault(snap.key, set()).add(filename)
                result.added.append((title, snap.display_name))

        for c in copies:
            if c is newest or c.key == studio_core.MAIN_KEY or c.running or c.activity >= newest.activity:
                continue
            data = session_format.portable(newest.data)
            own = tuple(k for k in c.data if k not in session_format.KNOWN_KEYS)
            for k in _LOCAL_FIELDS + _ACCOUNT_FIELDS + own:
                if k in c.data:
                    data[k] = c.data[k]
                else:
                    data.pop(k, None)
            if data != c.data:
                _write(c.path, data)
                result.refreshed.append((title, c.name))

    if newly_given:
        def _remember(m: dict) -> None:
            block = m.get(META_KEY)
            if not isinstance(block, dict):
                block = m[META_KEY] = {}
            g = block.get("given")
            if not isinstance(g, dict):
                g = block["given"] = {}
            for key, names in newly_given.items():
                g[key] = sorted(set(g.get(key) or []) | names)
            block["last_sync"] = now
        studio_core._mutate_studio_meta(_remember)
    return result
