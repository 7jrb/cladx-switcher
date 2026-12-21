# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Tidy the Code session lists of every account in one go: archive what only clutters them.

Archived, never deleted: a session leaves the list and stays under "Archived" in that account's
Claude, and one undo brings the whole batch back. What goes:

    duplicate   the same conversation listed in more than one account (a move from before the
                move archived its old copy): it stays where it was used last
    missing     its conversation file is no longer on this PC, so it cannot open
    empty       a start that was never carried on (a few KB) and not touched for IDLE_DAYS
    older       past the newest KEEP_PER_PROJECT of its project folder, not touched for IDLE_DAYS

Never touched: a starred session, a session answering right now, anything of Main (never written
to). Claude Desktop reads its list only when it starts, so each account is written while its window
is closed, the way move_all does: right away when it is closed, during one short restart when it is
open and idle, and for a window with an answer under way the marks are written now and show on its
next restart (it is never cut short).
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass

import claude_hold
import session_format
import studio_core
from i18n import tr

KEEP_PER_PROJECT = 5
IDLE_DAYS = 2
EMPTY_BYTES = 20_000
BATCH_PREF = "tidy_batches"            # {batch: {"at": epoch, "paths": [entry files]}}, the newest few
KEEP_BATCHES = 5
REASONS = ("duplicate", "missing", "empty", "older", "picked")


def keep_per_project() -> int:
    """How many sessions a tidy keeps in each project: the owner's choice in the history menu."""
    try:
        import studio_features

        return int(studio_features.history_prefs().get("tidy_keep") or KEEP_PER_PROJECT)
    except Exception:  # noqa: BLE001
        return KEEP_PER_PROJECT


@dataclass
class Item:
    session: object                    # studio_core.CodeSessionEntry
    reason: str                        # one of REASONS
    kept_in: str = ""                  # for a duplicate: the account it stays in


def reason_text(reason: str) -> str:
    return {"duplicate": tr('مكررة في حساب آخر'), "missing": tr('ملف المحادثة غير موجود على الجهاز'),
            "empty": tr('بداية لم تكتمل'), "older": tr('أقدم من آخر {0} في مشروعها', keep_per_project()),
            "picked": tr('اخترت أرشفتها')}.get(reason, reason)


def _entry(sess) -> dict:
    try:
        data = json.loads(sess.file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _used_at(sess, data: dict) -> float:
    """When this account last used the session (seconds)."""
    for key in ("lastFocusedAt", "lastActivityAt"):
        value = data.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value) / 1000.0
    return float(sess.sort_ts or 0)


def _project(sess) -> str:
    import studio_features

    try:
        return str(studio_features._folder_key(sess.cwd or ""))
    except Exception:  # noqa: BLE001
        return str(sess.cwd or "")


def _conversation_on_disk(sess) -> bool:
    """Its conversation is on this PC, under its own id or one it went on under (Claude Code starts
    a new id after a compact or a resume: the entry keeps them as lastAssistantCliSessionId and
    priorCliSessionIds). "Missing" only when none of them has a file."""
    data = _entry(sess)
    ids = [sess.cli_session_id, data.get("lastAssistantCliSessionId")]
    prior = data.get("priorCliSessionIds")
    ids += list(prior) if isinstance(prior, (list, dict)) else []
    return any(isinstance(c, str) and c and studio_core.find_cli_jsonl_path(c, sess.cwd) is not None for c in ids)


def plan(sessions: list | None = None, runs: dict | None = None, *, now: float | None = None,
         exists=None, keep: int | None = None) -> list[Item]:
    """What a tidy would archive, with why. Reads only."""
    now = time.time() if now is None else now
    keep = keep_per_project() if keep is None else keep
    sessions = studio_core.list_code_sessions(include_metrics=True) if sessions is None else sessions
    runs = studio_core.running_sessions() if runs is None else runs
    exists = exists or _conversation_on_disk
    idle = IDLE_DAYS * 86400

    pool = []
    for sess in sessions:
        if sess.source_key == studio_core.MAIN_KEY or not sess.cli_session_id:
            continue
        if getattr(sess, "is_archived", False):
            continue
        data = _entry(sess)
        if data.get("isArchived") or data.get("isStarred"):
            continue
        if any(r.busy for r in runs.get(sess.cli_session_id, ())):
            continue
        pool.append((sess, data, _used_at(sess, data)))

    out: list[Item] = []
    gone: set[int] = set()

    by_cli: dict[str, list] = {}
    for row in pool:
        by_cli.setdefault(row[0].cli_session_id, []).append(row)
    for rows in by_cli.values():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: r[2], reverse=True)
        stays = rows[0][0]
        for sess, _data, _at in rows[1:]:
            out.append(Item(sess, "duplicate", stays.source_name or stays.source_key))
            gone.add(id(sess))

    for sess, _data, at in pool:
        if id(sess) in gone:
            continue
        if not exists(sess):
            out.append(Item(sess, "missing"))
            gone.add(id(sess))
        elif (sess.raw_bytes or 0) and (sess.raw_bytes or 0) < EMPTY_BYTES and now - at > idle:
            out.append(Item(sess, "empty"))
            gone.add(id(sess))

    by_project: dict[str, list] = {}
    for sess, _data, at in pool:
        if id(sess) not in gone:
            by_project.setdefault(_project(sess), []).append((sess, at))
    for rows in by_project.values():
        rows.sort(key=lambda r: r[1], reverse=True)
        for sess, at in rows[keep:]:
            if now - at > idle:
                out.append(Item(sess, "older"))
    return out


@claude_hold.guarded
def run(items: list[Item]) -> dict:
    """Archive these items, account by account, each while its window is closed (see the module
    note). Returns {"archived": n, "by_account": {key: n}, "later": [keys], "batch": id}."""
    import move_all

    session_format.require()                 # before any window is closed for it
    by_account: dict[str, list[Item]] = {}
    for item in items:
        if item.session.source_key != studio_core.MAIN_KEY:
            by_account.setdefault(item.session.source_key, []).append(item)
    done_paths: list[str] = []
    counts: dict[str, int] = {}
    later: list[str] = []
    for key, group in by_account.items():
        def write(group=group, key=key) -> None:
            for item in group:
                try:
                    if studio_core.set_session_archived(item.session.file_path, True):
                        done_paths.append(str(item.session.file_path))
                        counts[key] = counts.get(key, 0) + 1
                except (OSError, ValueError):
                    continue
        if move_all._while_closed(key, write) == "later":
            later.append(key)
    batch = _log(done_paths)
    return {"archived": len(done_paths), "by_account": counts, "later": later, "batch": batch}


def archive(sessions: list) -> dict:
    """Archive sessions the owner picked (from the history menu), with the same undo as a tidy.
    Main's and starred ones are left as they are."""
    items = [Item(s, "picked") for s in sessions
             if s.source_key != studio_core.MAIN_KEY and not _entry(s).get("isStarred")]
    return run(items)


def _log(paths: list[str]) -> str:
    if not paths:
        return ""
    batch = uuid.uuid4().hex[:12]
    batches = studio_core.get_studio_pref(BATCH_PREF, {}) or {}
    batches = dict(batches) if isinstance(batches, dict) else {}
    batches[batch] = {"at": time.time(), "paths": paths}
    newest = sorted(batches, key=lambda b: batches[b].get("at", 0), reverse=True)[:KEEP_BATCHES]
    studio_core.set_studio_pref(BATCH_PREF, {b: batches[b] for b in newest})
    return batch


def last_batch() -> str:
    batches = studio_core.get_studio_pref(BATCH_PREF, {}) or {}
    if not isinstance(batches, dict) or not batches:
        return ""
    return max(batches, key=lambda b: batches[b].get("at", 0))


@claude_hold.guarded
def undo(batch: str) -> dict:
    """Bring a tidy's sessions back into their lists, each account while its window is closed."""
    import move_all
    from pathlib import Path

    session_format.require()
    batches = studio_core.get_studio_pref(BATCH_PREF, {}) or {}
    paths = [Path(p) for p in (batches.get(batch) or {}).get("paths", [])] if isinstance(batches, dict) else []
    by_account: dict[str, list[Path]] = {}
    for key in {s.source_key for s in studio_core.list_code_sessions(include_archived=True)}:
        for folder in studio_core._account_session_dirs(key):
            for p in paths:
                if folder in p.parents:
                    by_account.setdefault(key, []).append(p)
    back = 0
    for key, group in by_account.items():
        def write(group=group) -> None:
            nonlocal back
            for p in group:
                try:
                    if studio_core.set_session_archived(p, False):
                        back += 1
                except (OSError, ValueError):
                    continue
        move_all._while_closed(key, write)
    if isinstance(batches, dict) and batch in batches:
        batches = dict(batches)
        batches.pop(batch)
        studio_core.set_studio_pref(BATCH_PREF, batches)
    return {"restored": back}
