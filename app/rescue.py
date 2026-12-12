# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""«Move the sessions that stopped on a limit»: every Code session held up by a used-up account, to
the accounts that still have room, in one go.

What counts, read only from this PC:

    stopped   its last answer was a usage-limit notice (limit_watch.stopped_on_limit), and it was
              active in the last STOPPED_HOURS
    full      worked on in the last ACTIVE_MINUTES in an account at FULL_PCT or more of either window

Where each goes: the account its project is bound to (studio_features.project_account) when that one
has room, else the account with the most room left; each session placed counts against its target
(SPREAD points), so a handful of sessions spread over several accounts instead of filling one.
Nothing moves before the owner confirms the list; the move itself is move_all's (same session in
full, its model and effort, the old copy archived, one undo per source account).
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import studio_core

STOPPED_HOURS = 6
ACTIVE_MINUTES = 60
FULL_PCT = 95.0
SPREAD = 12.0                     # room points a placed session takes off its target


@dataclass
class Item:
    session: object               # studio_core.CodeSessionEntry
    target_key: str
    reason: str                   # "stopped" or "full"


def _room(snap) -> float:
    worst, _lbl, _rst = studio_core.account_bottleneck(snap)
    return -1.0 if worst < 0 else 100.0 - worst


def plan(snaps: list, sessions: list | None = None, runs: dict | None = None, *, now: float | None = None,
         stopped=None, bound=None, ready=None) -> list[Item]:
    """What a rescue would move, and where. Reads only."""
    now = time.time() if now is None else now
    sessions = studio_core.list_code_sessions() if sessions is None else sessions
    if stopped is None:
        import limit_watch

        stopped = limit_watch.stopped_on_limit
    if bound is None:
        import studio_features

        bound = studio_features.project_account
    ready = ready or studio_core.relay_target_ready
    by_key = {s.key: s for s in snaps}
    full = {s.key for s in snaps if (100.0 - _room(s)) >= FULL_PCT and _room(s) >= 0}
    targets = [s for s in snaps if not s.is_main and s.signed_in and s.key not in full and _room(s) > 0 and ready(s)]
    load: dict[str, float] = {}

    picked: list[tuple[object, str]] = []
    seen: set[str] = set()
    for sess in sorted(sessions, key=lambda s: float(s.sort_ts or 0), reverse=True):
        cli = sess.cli_session_id
        if not cli or cli in seen or getattr(sess, "is_archived", False) or sess.source_key not in by_key:
            continue
        age = now - float(sess.sort_ts or 0)
        reason = ""
        if age <= STOPPED_HOURS * 3600 and stopped(cli):
            reason = "stopped"
        elif sess.source_key in full and age <= ACTIVE_MINUTES * 60:
            reason = "full"
        if reason:
            seen.add(cli)
            picked.append((sess, reason))

    out: list[Item] = []
    for sess, reason in picked:
        choices = [t for t in targets if t.key != sess.source_key]
        if not choices:
            continue
        home = bound(str(sess.cwd or ""))
        pinned = next((t for t in choices if t.key == home), None)
        target = pinned or max(choices, key=lambda t: _room(t) - load.get(t.key, 0.0))
        load[target.key] = load.get(target.key, 0.0) + SPREAD
        out.append(Item(sess, target.key, reason))
    return out


def run(items: list[Item]) -> dict:
    """Move the planned sessions, one move_all per (source, target) pair. Returns the summed result:
    moved, verified (titles), problems [(title, why)], busy (titles waiting for their answer to end),
    batches (for undo), errors [(source, target, message)]."""
    import move_all

    groups: dict[tuple[str, str], list] = {}
    for item in items:
        groups.setdefault((item.session.source_key, item.target_key), []).append(item.session)
    runs = studio_core.running_sessions()
    total = {"moved": [], "verified": [], "problems": [], "busy": [], "batches": [], "errors": [], "waiting": []}
    for (source, target), sessions in groups.items():
        p = move_all.plan(source, target, sessions, runs)
        why = move_all.check(p)
        if why:
            total["errors"].append((source, target, why))
            continue
        total["waiting"].extend((s, target) for s in p.busy)
        if not p.movable:
            total["busy"].extend(s.title for s in p.busy)
            continue
        try:
            res = move_all.run(p, archive=studio_core.archive_on_move())
        except (OSError, RuntimeError, ValueError) as exc:
            total["errors"].append((source, target, str(exc)))
            continue
        total["moved"] += res["moved"]
        total["verified"] += res.get("verified", [])
        total["problems"] += res.get("problems", [])
        total["busy"] += res["busy"]
        if res.get("batch"):
            total["batches"].append(res["batch"])
    return total
