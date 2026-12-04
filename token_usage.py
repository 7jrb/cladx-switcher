"""How many tokens each account has used in Claude Code, read from the transcripts on this machine.

Every Claude Code session (the Code tab in Claude Desktop) writes a transcript under
~/.claude/projects; each answer in it carries the API's usage numbers. A session belongs to the
account whose profile lists it, so summing the transcripts gives tokens per account and per day.

    collect(progress, cancel)  -> report: {"accounts": {key: {"name", "days"}}, "other": {"days"}, "at"}
    totals(days, since)        -> {"input", "output", "cache_write", "cache_read", "total", "answers"}
    period_start(period)       -> first day of "today" / "7d" / "30d" / "all"

Only counts are read and kept (data/token_usage_cache.json), never message text. Transcripts can be
gigabytes, so each file is read once and then only from where the last read stopped.

What is not here: chats in the normal Claude window (outside the Code tab) keep no token numbers on
disk, and Claude Code sessions started from a terminal belong to no profile; they are listed apart
as "other".
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

import engine
import studio_core

FIELDS = ("input", "output", "cache_write", "cache_read")
CACHE_FILE: Path = engine.RUNTIME_DIR / "token_usage_cache.json"
CACHE_VERSION = 1
PERIODS = ("today", "7d", "30d", "all")
_lock = threading.Lock()


# --- one transcript ---------------------------------------------------------------- #
def _day_of(stamp) -> str:
    """Local calendar day of an ISO timestamp ("2026-12-04T03:10:00.123Z")."""
    try:
        text = str(stamp).replace("Z", "+00:00")
        return datetime.fromisoformat(text).astimezone().date().isoformat()
    except (TypeError, ValueError):
        return date.today().isoformat()


def _add(days: dict, day: str, usage: dict) -> None:
    row = days.setdefault(day, [0, 0, 0, 0, 0])
    row[0] += int(usage.get("input_tokens") or 0)
    row[1] += int(usage.get("output_tokens") or 0)
    row[2] += int(usage.get("cache_creation_input_tokens") or 0)
    row[3] += int(usage.get("cache_read_input_tokens") or 0)
    row[4] += 1


def read_file(path: Path, entry: dict | None = None) -> dict:
    """Usage per day in one transcript; continues from `entry` (an earlier result) when the file
    only grew. One answer is often written as several records with the same message id: counted once."""
    try:
        st = path.stat()
    except OSError:
        return entry or {"size": 0, "mtime": 0, "offset": 0, "last": "", "days": {}}
    if entry and entry.get("size") == st.st_size and entry.get("mtime") == int(st.st_mtime):
        return entry
    if not entry or st.st_size < int(entry.get("offset") or 0):
        entry = {"offset": 0, "last": "", "days": {}}
    entry = {"offset": int(entry.get("offset") or 0), "last": str(entry.get("last") or ""),
             "days": {d: list(v) for d, v in (entry.get("days") or {}).items()}}
    days, last, offset = entry["days"], entry["last"], entry["offset"]
    try:
        with path.open("rb") as f:
            f.seek(offset)
            for raw in f:
                if not raw.endswith(b"\n"):
                    break                                   # still being written: read it next time
                offset += len(raw)
                if b'"usage"' not in raw:
                    continue
                try:
                    rec = json.loads(raw)
                except ValueError:
                    continue
                msg = rec.get("message") if isinstance(rec, dict) else None
                usage = msg.get("usage") if isinstance(msg, dict) else None
                if not isinstance(usage, dict):
                    continue
                mid = str(msg.get("id") or rec.get("requestId") or rec.get("uuid") or "")
                if mid and mid == last:
                    continue
                last = mid
                _add(days, _day_of(rec.get("timestamp")), usage)
    except OSError:
        pass
    return {"size": st.st_size, "mtime": int(st.st_mtime), "offset": offset, "last": last, "days": days}


# --- all transcripts ---------------------------------------------------------------- #
def _load_cache() -> dict:
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("v") != CACHE_VERSION or not isinstance(data.get("files"), dict):
        return {}
    return data["files"]


def _save_cache(files: dict) -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"v": CACHE_VERSION, "files": files}, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, CACHE_FILE)
    except OSError:
        pass


def _transcripts(root: Path) -> list[Path]:
    out: list[Path] = []
    for base, _dirs, names in os.walk(root):
        out += [Path(base) / n for n in names if n.endswith(".jsonl")]
    return out


def _owner(path: Path, root: Path, by_cli: dict[str, str]) -> str | None:
    """The account key a transcript belongs to: its own session id, or the session folder that holds
    a helper agent's transcript (<project>/<session id>/subagents/agent-x.jsonl)."""
    if path.stem in by_cli:
        return by_cli[path.stem]
    try:
        parts = path.relative_to(root).parts[:-1]
    except ValueError:
        parts = ()
    for part in parts:
        if part in by_cli:
            return by_cli[part]
    return None


def _merge(into: dict, days: dict) -> None:
    for day, row in days.items():
        acc = into.setdefault(day, [0, 0, 0, 0, 0])
        for i, v in enumerate(row[:5]):
            acc[i] += int(v)


def collect(progress: Callable[[int, int], None] | None = None, cancel: Callable[[], bool] | None = None,
            *, root: Path | None = None, sessions: list | None = None, snapshots: list | None = None) -> dict:
    """Tokens per account and per day. The first run reads everything (it can take a while);
    later runs read only what was added since."""
    root = root or Path.home() / ".claude" / "projects"
    if sessions is None:
        sessions = studio_core.list_code_sessions(include_archived=True)
    if snapshots is None:
        snapshots = studio_core.list_account_snapshots(fetch_usage=False, use_disk_cache=True)
    names = {s.key: s.display_name for s in snapshots}
    by_cli = {s.cli_session_id: s.source_key for s in sessions if s.cli_session_id}
    for s in sessions:
        names.setdefault(s.source_key, s.source_name)
    report = {"accounts": {k: {"name": n, "days": {}} for k, n in names.items()},
              "other": {"days": {}}, "at": time.time()}
    files = _transcripts(root) if root.is_dir() else []
    with _lock:
        cache = _load_cache()
        fresh: dict = {}
        for i, path in enumerate(files):
            if cancel and cancel():
                break
            key = str(path)
            entry = read_file(path, cache.get(key))
            fresh[key] = entry
            owner = _owner(path, root, by_cli)
            if owner is None:
                _merge(report["other"]["days"], entry["days"])
            else:
                acc = report["accounts"].setdefault(owner, {"name": names.get(owner, owner), "days": {}})
                _merge(acc["days"], entry["days"])
            if progress and (i % 10 == 0 or i == len(files) - 1):
                progress(i + 1, len(files))
        if cancel and cancel():
            _save_cache({**cache, **fresh})          # keep what was read; the rest is read next time
        else:
            _save_cache(fresh)                       # files that no longer exist drop out
    return report


# --- reading a report ---------------------------------------------------------------- #
def period_start(period: str, today: date | None = None) -> str | None:
    today = today or date.today()
    if period == "today":
        return today.isoformat()
    if period == "7d":
        return (today - timedelta(days=6)).isoformat()
    if period == "30d":
        return (today - timedelta(days=29)).isoformat()
    return None


def totals(days: dict, since: str | None = None) -> dict:
    row = [0, 0, 0, 0, 0]
    for day, values in days.items():
        if since is None or day >= since:
            for i, v in enumerate(values[:5]):
                row[i] += int(v)
    out = dict(zip(FIELDS, row[:4]))
    out["total"] = sum(row[:4])
    out["answers"] = row[4]
    return out


def summary(report: dict, period: str = "all", today: date | None = None) -> dict:
    """Per-account totals for one period, biggest first, plus the sum of all accounts."""
    since = period_start(period, today)
    rows = []
    for key, acc in report.get("accounts", {}).items():
        t = totals(acc.get("days", {}), since)
        t.update(key=key, name=acc.get("name") or key)
        rows.append(t)
    rows.sort(key=lambda r: r["total"], reverse=True)
    all_t = {f: sum(r[f] for r in rows) for f in (*FIELDS, "total", "answers")}
    other = totals(report.get("other", {}).get("days", {}), since)
    return {"period": period, "since": since, "accounts": rows, "all": all_t, "other": other}


def compact(n: int | float) -> str:
    """21_815_927_242 -> "21.8B" (the same short form in every language)."""
    n = float(n or 0)
    for size, mark in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= size:
            value = n / size
            return f"{value:.1f}{mark}" if value < 100 else f"{value:.0f}{mark}"
    return f"{n:.0f}"
