# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Daily usage history per account, kept on this machine only (data/usage_history.json).

Claude reports usage as "% of the 7-day quota used so far". Each live refresh compares that number
with the previous one: the rise is the share of the weekly quota spent since then, and it is added
to today's total. A drop means the week reset, so the new value itself is what was spent since.
The peak of the 5-hour window is kept per day as well.

Nothing here talks to the network; it only reads the values the normal refresh already fetched.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import engine

HISTORY_FILE: Path = engine.RUNTIME_DIR / "usage_history.json"
KEEP_DAYS = 60
_RESET_DROP = 1.0          # a fall bigger than rounding noise means the weekly window reset
_LOCK = threading.Lock()


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts).date().isoformat()


def update(data: dict, key: str, rows, now: float) -> dict:
    """Fold one reading (`rows` = [(label, pct_used, reset), ...]) into `data`; returns `data`."""
    p5 = next((float(p) for lbl, p, _ in rows if lbl == "5h"), None)
    p7 = next((float(p) for lbl, p, _ in rows if lbl == "7d"), None)
    if p5 is None and p7 is None:
        return data
    acc = data.setdefault(key, {})
    days = acc.setdefault("days", {})
    today = days.setdefault(_day(now), {"used": 0.0, "peak5": 0.0})
    if p7 is not None:
        last = acc.get("last7")
        if isinstance(last, (int, float)):
            if p7 >= last:
                today["used"] = round(today["used"] + (p7 - last), 2)
            elif p7 < last - _RESET_DROP:
                today["used"] = round(today["used"] + p7, 2)
        acc["last7"] = p7
    if p5 is not None:
        today["peak5"] = max(float(today.get("peak5", 0.0)), p5)
    acc["seen"] = {"at": round(now), "rows": [[str(lbl), round(float(p), 1), str(rst or "")] for lbl, p, rst in rows]}
    cutoff = (datetime.fromtimestamp(now).date() - timedelta(days=KEEP_DAYS)).isoformat()
    for d in [d for d in days if d < cutoff]:
        del days[d]
    return data


def daily_series(data: dict, key: str, days: int = 14, today: date | None = None) -> list[tuple[date, float, float]]:
    """[(day, weekly-quota % used that day, 5h peak %), ...] oldest first, zero-filled."""
    today = today or date.today()
    stored = (data.get(key) or {}).get("days") or {}
    out = []
    for back in range(days - 1, -1, -1):
        d = today - timedelta(days=back)
        rec = stored.get(d.isoformat()) or {}
        out.append((d, float(rec.get("used", 0.0)), float(rec.get("peak5", 0.0))))
    return out


def has_data(data: dict, key: str) -> bool:
    return bool((data.get(key) or {}).get("days"))


def load() -> dict:
    return engine.load_state_file(HISTORY_FILE)


def record(snapshots, now: float | None = None) -> None:
    """Add the live readings of every account that has them (called after a usage refresh)."""
    now = time.time() if now is None else now
    readings = [(s.key, list(s.rows)) for s in snapshots if getattr(s, "usage_fetched", False) and s.rows]
    if not readings:
        return
    with _LOCK:
        try:
            data = engine.state_file_to_save(HISTORY_FILE)
            for key, rows in readings:
                update(data, key, rows, now)
            engine.save_state_file(HISTORY_FILE, json.dumps(data, ensure_ascii=False).encode("utf-8"))
        except OSError:
            pass                              # this reading is missed; the days before it stay


def last_reading(data: dict, key: str, now: float, max_age: float = 6 * 3600) -> list[tuple[str, float, str]]:
    """The latest rows the app saw for `key`, if not older than `max_age` seconds (else [])."""
    seen = (data.get(key) or {}).get("seen") or {}
    try:
        if now - float(seen.get("at", 0)) > max_age:
            return []
        return [(str(lbl), float(p), str(rst)) for lbl, p, rst in seen.get("rows", [])]
    except (TypeError, ValueError):
        return []


def forget(key: str) -> None:
    """Drop a deleted account's history."""
    with _LOCK:
        try:
            data = engine.state_file_to_save(HISTORY_FILE)
            if data.pop(key, None) is not None:
                engine.save_state_file(HISTORY_FILE, json.dumps(data, ensure_ascii=False).encode("utf-8"))
        except OSError:
            pass


# --- forecast & weekly report ------------------------------------------------ #
def parse_reset(text: str) -> float:
    """Epoch seconds of an ISO reset time from the usage endpoint ("" or junk -> 0)."""
    if not text:
        return 0.0
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def pace_per_day(data: dict, key: str, now: float, days: int = 3) -> float | None:
    """Average share of the weekly quota spent per day lately (the last `days` days plus today).

    None until there is enough history to say anything (less than half a day of readings, or
    nothing spent at all).
    """
    stored = (data.get(key) or {}).get("days") or {}
    if not stored:
        return None
    today = datetime.fromtimestamp(now).date()
    first = min(stored)
    span_days = 0.0
    total = 0.0
    for back in range(days, -1, -1):
        d = today - timedelta(days=back)
        if d.isoformat() < first:
            continue
        total += float((stored.get(d.isoformat()) or {}).get("used", 0.0))
        if back == 0:
            midnight = datetime.combine(today, datetime.min.time()).timestamp()
            span_days += max(0.0, min(1.0, (now - midnight) / 86400))
        else:
            span_days += 1.0
    if span_days < 0.5 or total <= 0:
        return None
    return total / span_days


def forecast(data: dict, key: str, rows, now: float) -> dict | None:
    """When does the weekly quota run out at the recent pace, and does it last until the reset?

    {"pct": 61.0, "pace": 14.2, "reset": epoch, "runs_out": epoch | 0, "lasts": bool}
    """
    p7 = next(((float(p), r) for lbl, p, r in rows if lbl == "7d"), None)
    if p7 is None:
        return None
    pct, reset_text = p7
    reset = parse_reset(reset_text)
    if reset <= now:
        reset = 0.0                          # that week already renewed: its reset says nothing now
    pace = pace_per_day(data, key, now)
    if pace is None:
        return {"pct": pct, "pace": 0.0, "reset": reset, "runs_out": 0.0, "lasts": True}
    runs_out = now + max(0.0, 100.0 - pct) / pace * 86400
    horizon = reset if reset else now + 7 * 86400   # unknown or just renewed: a week runs 7 days at most
    return {"pct": pct, "pace": round(pace, 1), "reset": reset, "runs_out": runs_out,
            "lasts": runs_out >= horizon}


def week_used(data: dict, key: str, today: date | None = None) -> float:
    """Weekly-quota % spent in the last 7 days."""
    return round(sum(used for _, used, _ in daily_series(data, key, 7, today)), 1)


def weekly_report(data: dict, relays: list[dict], keys, now: float) -> dict:
    """Last 7 days: % used per account, the busiest one, and what relays saved."""
    today = datetime.fromtimestamp(now).date()
    per = {k: week_used(data, k, today) for k in keys}
    since = now - 7 * 86400
    recent = [r for r in relays if float(r.get("ts") or 0) >= since]
    saved = sum(max(0, int(r.get("raw_tokens") or 0) - int(r.get("est_tokens") or 0))
                for r in recent if r.get("mode") == "compact")
    busiest = max(per, key=per.get) if per and max(per.values()) > 0 else ""
    return {"per_account": per, "busiest": busiest, "relays": len(recent), "tokens_saved": saved}


def week_id(now: float) -> str:
    y, w, _ = datetime.fromtimestamp(now).isocalendar()
    return f"{y}-W{w:02d}"


def clear() -> None:
    """Delete every account's history (Settings -> clear usage history), and the copies kept of it."""
    with _LOCK:
        for path in (HISTORY_FILE, HISTORY_FILE.with_suffix(".bak"), HISTORY_FILE.with_suffix(".damaged")):
            try:
                path.unlink()
            except OSError:
                pass
