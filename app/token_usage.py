# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""How many tokens each account has used in Claude Code, read from the transcripts on this machine.

Every Claude Code session (the Code tab in Claude Desktop) writes a transcript under
~/.claude/projects; each answer in it carries the API's usage numbers. A session belongs to the
account whose profile lists it, so summing the transcripts gives tokens per account and per day.

    collect(progress, cancel)  -> report: {"accounts": {key: {"name", "days"}}, "other": {"days"}, "at"}
    totals(days, since)        -> {"input", "output", "cache_write", "cache_read", "total", "answers", "cost"}
    period_start(period)       -> first day of "today" / "7d" / "30d" / "all"

Only counts are read and kept (data/token_usage_cache.json), never message text. Transcripts can be
gigabytes, so each file is read once and then only from where the last read stopped.

Counting rules (checked against 13 GB of real transcripts):
  * One answer is written as several records (thinking, text, each tool call) with the same message
    id while it streams; the LAST record holds the final numbers (output grows), so that one counts.
  * A forked or continued session copies earlier answers into its new transcript under the same
    message ids; an answer counts once across all files, not once per copy.
  * A session listed in several accounts (a relay copy, the shared session library) counts for the
    account it started in, not whichever copy happens to be read last.

"cost" is what the same tokens would cost at Anthropic's API prices (see PRICES): each kind of token
weighted by its own price, so a huge cache-read total stops looking like a huge spend. It is an
estimate for comparing accounts and days; subscription limits use Anthropic's own, unpublished
weighting, which the 5-hour and weekly rings read directly.

What is not here: chats in the normal Claude window (outside the Code tab) keep no token numbers on
disk, and Claude Code sessions started from a terminal belong to no profile; they are listed apart
as "other".

A deleted account keeps its row ("removed": True, key REMOVED + its key): before its folder goes,
studio_core notes the sessions it started (studio_core.removed_accounts()).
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
CACHE_VERSION = 2                      # 2: per-answer records (cross-file dedupe) and cost
# USD per million tokens: (input, output, cache read). Cache writes cost 1.25x input (5-minute cache).
# Anthropic list prices as of 2026-11; the family rows below catch ids this table does not name.
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-fable-5-2": (8.0, 40.0, 0.20), "claude-mythos-5-2": (8.0, 40.0, 0.20),
    "claude-fable-5-1": (10.0, 50.0, 1.00), "claude-mythos-5-1": (10.0, 50.0, 1.00),
    "claude-fable-5": (10.0, 50.0, 1.00),
    "claude-opus-5-5": (4.0, 20.0, 0.20), "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50), "claude-opus-4-7": (5.0, 25.0, 0.50), "claude-opus-4-6": (5.0, 25.0, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10), "claude-sonnet-5": (2.0, 10.0, 0.20), "claude-sonnet-4-6": (3.0, 15.0, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01), "claude-haiku-4-5": (1.0, 5.0, 0.10),
}
_FAMILY = (("fable", "claude-fable-5-2"), ("mythos", "claude-fable-5-2"), ("opus", "claude-opus-5-5"),
           ("sonnet", "claude-sonnet-5-5"), ("haiku", "claude-haiku-5-5"))
CACHE_WRITE_FACTOR = 1.25
PERIODS = ("today", "7d", "30d", "all")
REMOVED = "removed:"                   # report key prefix of a deleted account
_lock = threading.Lock()


# --- one transcript ---------------------------------------------------------------- #
def _day_of(stamp) -> str:
    """Local calendar day of an ISO timestamp ("2026-12-04T03:10:00.123Z")."""
    try:
        text = str(stamp).replace("Z", "+00:00")
        return datetime.fromisoformat(text).astimezone().date().isoformat()
    except (TypeError, ValueError):
        return date.today().isoformat()


def price_of(model: str) -> tuple[float, float, float] | None:
    """(input, output, cache read) USD per million tokens, or None for a non-model ("<synthetic>")."""
    m = str(model or "").lower().replace(".", "-")
    if m in PRICES:
        return PRICES[m]
    for word, fallback in _FAMILY:
        if word in m:
            return PRICES[fallback]
    return None


def answer_cost(model: str, inp: int, out: int, cw: int, cr: int) -> int:
    """API-price cost of one answer in micro-dollars (tokens x USD-per-million = micro-USD)."""
    p = price_of(model)
    if p is None:
        return 0
    return round(inp * p[0] + out * p[1] + cw * p[0] * CACHE_WRITE_FACTOR + cr * p[2])


def _record(day: str, model: str, usage: dict) -> list:
    """[day, input, output, cache write, cache read, cost micro-USD] for one answer."""
    inp = int(usage.get("input_tokens") or 0)
    out = int(usage.get("output_tokens") or 0)
    cw = int(usage.get("cache_creation_input_tokens") or 0)
    cr = int(usage.get("cache_read_input_tokens") or 0)
    return [day, inp, out, cw, cr, answer_cost(model, inp, out, cw, cr)]


def _days_of(answers: dict) -> dict:
    days: dict = {}
    for rec in answers.values():
        _add_record(days, rec)
    return days


def _add_record(days: dict, rec: list) -> None:
    row = days.setdefault(rec[0], [0, 0, 0, 0, 0, 0])
    row[0] += rec[1]
    row[1] += rec[2]
    row[2] += rec[3]
    row[3] += rec[4]
    row[4] += 1
    row[5] += rec[5]


def read_file(path: Path, entry: dict | None = None) -> dict:
    """Usage in one transcript, per answer ("answers": {message id: record}) and per day ("days");
    continues from `entry` (an earlier result) when the file only grew. An answer written as several
    records keeps the last one, which holds its final numbers."""
    try:
        st = path.stat()
    except OSError:
        return entry or {"size": 0, "mtime": 0, "offset": 0, "answers": {}, "days": {}}
    if entry and entry.get("size") == st.st_size and entry.get("mtime") == int(st.st_mtime):
        return entry
    if not entry or st.st_size < int(entry.get("offset") or 0) or not isinstance(entry.get("answers"), dict):
        entry = {"offset": 0, "answers": {}}
    answers = {k: list(v) for k, v in entry["answers"].items()}
    offset = int(entry.get("offset") or 0)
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
                mid = str(msg.get("id") or rec.get("requestId") or rec.get("uuid") or "") or f"@{offset}"
                answers[mid] = _record(_day_of(rec.get("timestamp")), str(msg.get("model") or ""), usage)
    except OSError:
        pass
    return {"size": st.st_size, "mtime": int(st.st_mtime), "offset": offset, "answers": answers,
            "days": _days_of(answers)}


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


def _copies_made() -> set[str]:
    """Session list files the studio itself wrote into other accounts (relays, shared library)."""
    meta = studio_core.load_studio_meta()
    made: set[str] = set()
    for item in meta.get("relay_log") or []:
        if isinstance(item, dict) and item.get("dest_file"):
            made.add(str(Path(item["dest_file"])).lower())
    given = (meta.get("shared_sessions") or {}).get("given") if isinstance(meta.get("shared_sessions"), dict) else None
    if isinstance(given, dict):
        for key, names in given.items():
            for name in names if isinstance(names, list) else []:
                made.add(f"{key}\0{name}".lower())
    return made


def owners(sessions: list) -> dict[str, str]:
    """cliSessionId -> account key. A session listed in several accounts belongs to the one whose
    entry was not a copy made by the studio (the account it started in)."""
    made = _copies_made()
    by: dict[str, list] = {}
    for s in sessions:
        if getattr(s, "cli_session_id", ""):
            by.setdefault(s.cli_session_id, []).append(s)
    out: dict[str, str] = {}
    for cli, entries in by.items():
        def is_copy(s) -> bool:
            path = str(getattr(s, "file_path", "") or "")
            return (bool(path) and path.lower() in made) or \
                f"{s.source_key}\0{getattr(s, 'filename', '')}".lower() in made
        originals = [s for s in entries if not is_copy(s)] or entries
        out[cli] = originals[0].source_key
    return out


def _merge_answers(into: dict, answers: dict, seen: set) -> None:
    """Add each answer not counted yet (a forked or continued session repeats earlier ones)."""
    for mid, rec in answers.items():
        if mid in seen:
            continue
        seen.add(mid)
        _add_record(into, rec)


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
    by_cli = owners(sessions)
    for s in sessions:
        names.setdefault(s.source_key, s.source_name)
    report = {"accounts": {k: {"name": n, "days": {}} for k, n in names.items()},
              "other": {"days": {}}, "at": time.time()}
    for key, info in studio_core.removed_accounts().items():     # deleted here: still theirs
        ids = [x for x in info.get("sessions") or [] if isinstance(x, str) and x]
        if not ids:
            continue
        report["accounts"][REMOVED + key] = {"name": str(info.get("name") or key), "days": {}, "removed": True}
        for cli in ids:
            by_cli[cli] = REMOVED + key       # where it started, even if a moved copy lives on elsewhere
    files = sorted(_transcripts(root)) if root.is_dir() else []     # fixed order: who counts a repeat
    seen: set[str] = set()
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
                _merge_answers(report["other"]["days"], entry.get("answers") or {}, seen)
            else:
                acc = report["accounts"].setdefault(owner, {"name": names.get(owner, owner), "days": {}})
                _merge_answers(acc["days"], entry.get("answers") or {}, seen)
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
    row = [0, 0, 0, 0, 0, 0]
    for day, values in days.items():
        if since is None or day >= since:
            for i, v in enumerate(values[:6]):
                row[i] += int(v)
    out = dict(zip(FIELDS, row[:4]))
    out["total"] = sum(row[:4])
    out["answers"] = row[4]
    out["cost"] = row[5] / 1_000_000            # USD at API prices
    return out


def summary(report: dict, period: str = "all", today: date | None = None) -> dict:
    """Per-account totals for one period, biggest first, plus the sum of all accounts."""
    since = period_start(period, today)
    rows = []
    for key, acc in report.get("accounts", {}).items():
        t = totals(acc.get("days", {}), since)
        if acc.get("removed") and not t["total"]:
            continue                                            # a deleted account with nothing in this period
        t.update(key=key, name=acc.get("name") or key, removed=bool(acc.get("removed")))
        rows.append(t)
    rows.sort(key=lambda r: r["cost"], reverse=True)          # who really used the most, not who cached most
    all_t = {f: sum(r[f] for r in rows) for f in (*FIELDS, "total", "answers", "cost")}
    other = totals(report.get("other", {}).get("days", {}), since)
    return {"period": period, "since": since, "accounts": rows, "all": all_t, "other": other}


def money(usd: float) -> str:
    """12345.6 -> "$12,346"; 3.2 -> "$3.20" (the same form in every language)."""
    usd = float(usd or 0)
    return f"${usd:,.2f}" if usd < 100 else f"${usd:,.0f}"


def compact(n: int | float) -> str:
    """21_815_927_242 -> "21.8B" (the same short form in every language)."""
    n = float(n or 0)
    for size, mark in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= size:
            value = n / size
            return f"{value:.1f}{mark}" if value < 100 else f"{value:.0f}{mark}"
    return f"{n:.0f}"
