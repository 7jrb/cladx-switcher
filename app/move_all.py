# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Move every Code session of one account to another, as they are, in one go.

A session on this PC is two things: its conversation, one file in ~/.claude/projects that every
account reads, and a small entry in each account's own list. So moving all of an account's sessions
copies no conversation and sends nothing anywhere (no tokens): the other account gets an entry for
each, with the same conversation, its model and its effort, and the old entries are archived, so a
session never shows in two accounts.

Claude Desktop reads its list only when it starts, so each side is written while its window is
closed: right away when it already is, or during one short restart of a window with nothing
answering. Closed means its Claude is not running: X only hides it to the tray, and a hidden one is
restarted like an open one. A window where a session is answering is never cut short:
  * a session answering right now is left out, and the app moves it once it stops;
  * a target window with an answer under way refuses the whole move until it is done;
  * a source window with an answer under way gets its archive marks now, and shows them on its next
    restart.
Main is never written to: its sessions can move out (and stay listed there), nothing moves in.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import claude_hold
import session_format
import studio_core
from i18n import tr


@dataclass
class Plan:
    source_key: str
    target_key: str
    movable: list = field(default_factory=list)     # CodeSessionEntry: they move now
    busy: list = field(default_factory=list)        # answering right now: they move once they stop


def plan(source_key: str, target_key: str, sessions: list | None = None, runs: dict | None = None) -> Plan:
    """What a move of everything from `source_key` to `target_key` would do. Reads only."""
    sessions = studio_core.list_code_sessions() if sessions is None else sessions
    runs = studio_core.running_sessions() if runs is None else runs
    out = Plan(source_key, target_key)
    for sess in sessions:
        if sess.source_key != source_key or not sess.cli_session_id or getattr(sess, "is_archived", False):
            continue
        busy = any(r.busy for r in runs.get(sess.cli_session_id, ()))
        (out.busy if busy else out.movable).append(sess)
    out.movable.sort(key=lambda s: float(s.sort_ts or 0), reverse=True)
    return out


def check(p: Plan) -> str:
    """Why this move cannot run, in a sentence for the owner; "" when it can."""
    if p.target_key == p.source_key:
        return tr('الحساب الهدف هو نفس الحساب المصدر.')
    if p.target_key == studio_core.MAIN_KEY:
        return tr('لا ننقل جلسات إلى الحساب الرئيسي: البرنامج لا يكتب فيه أبداً.')
    if not studio_core._account_session_dirs(p.target_key):
        return tr('افتح تبويب Code في الحساب الهدف مرة واحدة أولاً، ثم انقل.')
    if not session_format.writable():
        return str(session_format.FormatChanged(session_format.state()))
    if not p.movable and not p.busy:
        return tr('لا توجد جلسات في هذا الحساب لنقلها.')
    return ""


def _while_closed(key: str, write) -> str:
    """Run `write` while `key`'s Claude is closed. "done" (it was not running), "restart" (restarted once
    around the write), or "later" (a session there is answering: written now, shown on its next
    restart; the window is never cut short)."""
    how = studio_core.window_plan(key)
    if how == "restart":
        studio_core.restart_account(key, between=write)
    else:
        write()
    return how


@claude_hold.guarded
def run(p: Plan, *, archive: bool = True) -> dict:
    """Move `p.movable` now. Returns what happened, for the result message and the undo:
    moved (titles), created (entries new in the target), skipped_deleted (removed there by the owner),
    archived ("done" / "restart" / "later" / "main" / "off"), target_how, batch (for undo), and what
    reading the target back found: verified (titles in place) and problems ([(title, why)])."""
    why = check(p)
    if why:
        raise ValueError(why)
    if p.movable and studio_core.window_plan(p.target_key) == "later":
        raise RuntimeError(tr('جلسة تعمل الآن في الحساب الهدف: انتظر حتى تنتهي من ردّها ثم انقل.'))
    moved, created, deleted = [], [], []
    given: dict[str, tuple[str, str]] = {}

    def write_target() -> None:
        for sess in p.movable:
            existed = studio_core._entry_for(p.target_key, sess.cli_session_id) is not None
            model, effort = studio_core.session_settings(sess)
            if studio_core.prewrite_entry(sess, p.target_key, model, effort):
                given[sess.cli_session_id] = (model, effort)
                moved.append(sess)
                if not existed:
                    created.append(sess)
            else:
                deleted.append(sess)

    target_how = _while_closed(p.target_key, write_target) if p.movable else "done"

    archived = "off"
    if archive and moved:
        if p.source_key == studio_core.MAIN_KEY:
            archived = "main"
        else:
            def archive_source() -> None:
                for sess in moved:
                    try:
                        studio_core.set_session_archived(sess.file_path, True)
                    except (OSError, ValueError):
                        continue
            archived = _while_closed(p.source_key, archive_source)
    batch = _log(p, moved, created, archived not in ("off", "main"))
    checked = verify(p.target_key, moved, given)
    if target_how == "done" and moved:
        studio_core.focus_or_launch_account(p.target_key, minimize_others=False)   # go on there
    elif archived == "restart" and moved:
        studio_core.front_again(p.source_key, p.target_key)    # the relaunched source took the front
    return {"moved": [s.title for s in moved], "created": len(created), "skipped_deleted": [s.title for s in deleted],
            "busy": [s.title for s in p.busy], "archived": archived, "target_how": target_how, "batch": batch,
            "verified": checked["ok"], "problems": checked["problems"]}


def verify(target_key: str, moved: list, settings: dict | None = None) -> dict:
    """Read back, from disk, what the move wrote: each moved session must now have an entry in the
    target's own list, not archived, keyed to the same conversation, with the model and effort it
    was given, and its conversation file must still be on this PC. Reads only.
    Returns {"ok": [titles], "problems": [(title, why)]}."""
    import json

    settings = settings or {}
    ok, problems = [], []
    for sess in moved:
        path = studio_core._entry_for(target_key, sess.cli_session_id)
        if path is None:
            problems.append((sess.title, tr('لا توجد في قائمة الحساب الهدف')))
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            problems.append((sess.title, tr('ملفها في الحساب الهدف لا يُقرأ')))
            continue
        if not isinstance(data, dict) or data.get("cliSessionId") != sess.cli_session_id:
            problems.append((sess.title, tr('ملفها في الحساب الهدف لا يُقرأ')))
            continue
        if data.get("isArchived"):
            problems.append((sess.title, tr('مؤرشفة في الحساب الهدف')))
            continue
        model, effort = settings.get(sess.cli_session_id, ("", ""))
        if (model and data.get("model") != model) or (effort and data.get("effort") != effort):
            problems.append((sess.title, tr('الموديل أو الجهد لم يُحفظ')))
            continue
        if studio_core.find_cli_jsonl_path(sess.cli_session_id, sess.cwd) is None:
            problems.append((sess.title, tr('ملف المحادثة غير موجود على الجهاز')))
            continue
        ok.append(sess.title)
    return {"ok": ok, "problems": problems}


def _log(p: Plan, moved: list, created: list, archived: bool) -> str:
    """One history row per session (each keeps its own undo), all sharing one batch id."""
    if not moved:
        return ""
    batch, now = uuid.uuid4().hex[:12], time.time()
    made = {s.cli_session_id for s in created}

    def _apply(meta: dict) -> None:
        log = meta.get("relay_log")
        if not isinstance(log, list):
            log = []
            meta["relay_log"] = log
        for sess in moved:
            row = {"title": sess.title, "source_key": p.source_key, "target_key": p.target_key, "ts": now,
                   "mode": "resume", "cli": sess.cli_session_id, "source_file": str(sess.file_path),
                   "raw_tokens": int(sess.raw_tokens or 0), "batch": batch}
            if archived:
                row["archived_source"] = True
            if sess.cli_session_id in made:
                entry = studio_core._entry_for(p.target_key, sess.cli_session_id)
                if entry is not None:
                    row["made_entry"] = str(entry)          # removed again by undo_batch
            log.append(row)
        del log[:-max(100, len(moved) + 20)]

    studio_core._mutate_studio_meta(_apply)
    return batch


def batch_rows(batch: str) -> list[dict]:
    log = studio_core.load_studio_meta().get("relay_log")
    return [dict(x) for x in log if isinstance(x, dict) and x.get("batch") == batch] if isinstance(log, list) and batch else []


@claude_hold.guarded
def undo_batch(batch: str) -> dict:
    """Put a whole move back: the old entries out of the archive, and the entries the move created in
    the other account removed (an entry that was there before stays). Each side while its window is
    closed, as for the move."""
    rows = batch_rows(batch)
    if not rows:
        return {"restored": 0}
    session_format.require()                  # before any window is closed for it
    source_key, target_key = str(rows[0]["source_key"]), str(rows[0]["target_key"])
    restored = 0

    def remove_made() -> None:
        for row in rows:
            path = row.get("made_entry")
            if path and str(path).endswith(".json"):
                try:
                    Path(str(path)).unlink(missing_ok=True)
                except OSError:
                    pass

    def unarchive() -> None:
        nonlocal restored
        for row in rows:
            if row.get("archived_source") and row.get("source_file"):
                try:
                    studio_core.set_session_archived(Path(str(row["source_file"])), False)
                    restored += 1
                except (OSError, ValueError):
                    pass

    if any(r.get("made_entry") for r in rows) and target_key != studio_core.MAIN_KEY:
        _while_closed(target_key, remove_made)
    if any(r.get("archived_source") for r in rows) and source_key != studio_core.MAIN_KEY:
        _while_closed(source_key, unarchive)

    def _apply(meta: dict) -> None:
        log = meta.get("relay_log")
        if isinstance(log, list):
            meta["relay_log"] = [x for x in log if not (isinstance(x, dict) and x.get("batch") == batch)]

    studio_core._mutate_studio_meta(_apply)
    return {"restored": restored, "count": len(rows)}
