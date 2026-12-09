# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Notice when a Code session stops on a usage limit, so it can be moved to another account at once.

Claude Code writes its own notice ("You've hit your limit", rate_limit errors) into the session's
transcript as a synthetic assistant message. Only transcripts written in the last few minutes are
looked at, and only their last few kilobytes are read. No network, no tokens.
"""
from __future__ import annotations

import datetime
import json
import os
import time
from pathlib import Path

PROJECTS_ROOT = Path.home() / ".claude" / "projects"
RECENT_SECONDS = 15 * 60
_TAIL_BYTES = 64 * 1024


def _is_limit_notice(rec: dict) -> bool:
    msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    synthetic = bool(rec.get("isApiErrorMessage")) or msg.get("model") == "<synthetic>"
    if not synthetic:
        return False
    error = str(rec.get("error") or "")
    if error:                       # e.g. authentication_failed ("Login reached its time limit") is not quota
        return error in ("rate_limit", "usage_limit")
    content = msg.get("content")
    text = content if isinstance(content, str) else " ".join(
        str(b.get("text") or "") for b in content or [] if isinstance(b, dict))
    low = text.lower()
    return "limit" in low and "login" not in low and any(w in low for w in ("hit", "reached", "resets", "usage"))


def last_record(path: Path) -> dict | None:
    """The last complete user/assistant record of a transcript (reads only the tail)."""
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            f.seek(max(0, size - _TAIL_BYTES))
            tail = f.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    for line in reversed(tail.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("type") in ("user", "assistant"):
            return rec
    return None


def stopped_on_limit(cli_session_id: str, root: Path | None = None) -> bool:
    """Did this conversation's last answer end on a usage-limit notice? (Its transcript only.)"""
    root = root or PROJECTS_ROOT
    try:
        folders = [d.path for d in os.scandir(root) if d.is_dir()]
    except OSError:
        return False
    for folder in folders:
        path = Path(folder) / f"{cli_session_id}.jsonl"
        if path.is_file():
            rec = last_record(path)
            return rec is not None and rec.get("type") == "assistant" and _is_limit_notice(rec)
    return False


PRIMED = "__primed__"


def prime(seen: set[str], now: float | None = None, root: Path | None = None) -> None:
    """First look after the app starts: remember the stops already on disk without reporting them,
    so opening the app does not fire one notification per old session."""
    scan(seen, now, root)
    seen.add(PRIMED)


def scan(seen: set[str], now: float | None = None, root: Path | None = None) -> list[str]:
    """CLI session ids that just stopped on a limit and were not reported yet (adds them to `seen`)."""
    now = time.time() if now is None else now
    root = root or PROJECTS_ROOT
    hits: list[str] = []
    try:
        project_dirs = [d for d in os.scandir(root) if d.is_dir()]
    except OSError:
        return hits
    for d in project_dirs:
        try:
            entries = list(os.scandir(d.path))
        except OSError:
            continue
        for e in entries:
            if not e.name.endswith(".jsonl"):
                continue
            try:
                mtime = e.stat().st_mtime
            except OSError:
                continue
            if now - mtime > RECENT_SECONDS:
                continue
            cli = e.name[:-len(".jsonl")]
            marker = f"{cli}@{int(mtime)}"
            if marker in seen:
                continue
            seen.add(marker)
            rec = last_record(Path(e.path))
            if rec is None or rec.get("type") != "assistant" or not _is_limit_notice(rec):
                continue
            # One stop is one notice. The file's time alone is not enough: Claude keeps writing other
            # records after a stop (so the time moves on), and a fork or copy starts with the old stop.
            stamp = _notice_time(rec)
            if stamp is not None and now - stamp > RECENT_SECONDS:
                continue                                    # an old stop, only touched or copied now
            key = f"notice:{rec.get('uuid')}" if rec.get("uuid") else ""
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            hits.append(cli)
    return hits


def _notice_time(rec: dict) -> float | None:
    """When Claude wrote the notice (its own timestamp), or None if it has none."""
    raw = str(rec.get("timestamp") or "")
    if not raw:
        return None
    try:
        return datetime.datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
