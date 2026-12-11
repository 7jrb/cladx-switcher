# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Automatic error and crash reports, for owners who switch them on.

Off until the owner says yes: the studio asks once (and again only after a crash, while it has
never been answered), and Settings has the switch. When on, these go to the developer's channel
by themselves, each one the cleaned report diagnostics.report() builds (versions, the error, the end
of crash.log; no e-mail, no account or Windows user name, no token):

    crash      the app closed on a native crash: found in crash.log at the next start
    error      an uncaught Python error, or a background job of the window that failed
    problem    something the app checked and found wrong (a move that did not land, say)

Sparing on purpose: the same error goes once a week at most (by its signature), and no more than
DAILY_LIMIT reports leave in a day. Sending never raises and never blocks the window.
"""
from __future__ import annotations

import datetime
import hashlib
import re
import threading
import time

PREF = "auto_reports"                    # True / False; missing = never answered
STATE_PREF = "auto_reports_state"        # {"day", "count", "seen": {signature: epoch}, "log_pos"}
DAILY_LIMIT = 8
REPEAT_AFTER = 7 * 24 * 3600             # the same signature again only after a week
CRASH_MARKERS = ("Windows fatal exception", "Fatal Python error", "] Qt fatal:")
KINDS = {"crash": "crash", "error": "error", "problem": "problem"}

_lock = threading.Lock()


# --- the owner's answer ---------------------------------------------------------------------------- #
def enabled() -> bool:
    import studio_core

    return studio_core.get_studio_pref(PREF, None) is True


def answered() -> bool:
    import studio_core

    return studio_core.get_studio_pref(PREF, None) in (True, False)


def set_enabled(on: bool) -> None:
    import studio_core

    studio_core.set_studio_pref(PREF, bool(on))


# --- what makes two reports the same ---------------------------------------------------------------- #
def signature(kind: str, text: str) -> str:
    """Same error, same signature: numbers, addresses, thread ids and times do not count."""
    body = re.sub(r"0x[0-9a-fA-F]+", "#", str(text))
    body = re.sub(r"\d+", "#", body)
    body = re.sub(r"\s+", " ", body).strip()
    return hashlib.sha256(f"{kind}|{body}".encode("utf-8", "replace")).hexdigest()[:16]


def _state() -> dict:
    import studio_core

    st = studio_core.get_studio_pref(STATE_PREF, None)
    return dict(st) if isinstance(st, dict) else {}


def _save_state(st: dict) -> None:
    import studio_core

    studio_core.set_studio_pref(STATE_PREF, st)


def _admit(sig: str, now: float) -> bool:
    """Count this report in, or say no (sent this week already, or the day's limit is used)."""
    st = _state()
    today = datetime.date.fromtimestamp(now).isoformat()
    if st.get("day") != today:
        st["day"], st["count"] = today, 0
    seen = {k: v for k, v in (st.get("seen") or {}).items()
            if isinstance(v, (int, float)) and now - v < REPEAT_AFTER}
    if sig in seen or int(st.get("count") or 0) >= DAILY_LIMIT:
        return False
    seen[sig] = now
    st["seen"], st["count"] = seen, int(st.get("count") or 0) + 1
    _save_state(st)
    return True


# --- sending ---------------------------------------------------------------------------------------- #
def _send_now(kind: str, error: str, where: str, detail: str) -> bool:
    import diagnostics

    try:
        text = diagnostics.report(error=error, where=where)
        if detail:
            text += "\n--- details ---\n" + diagnostics.clean(detail)
        return diagnostics.send(text, kind=KINDS.get(kind, "error"))
    except Exception:  # noqa: BLE001 - a report must never raise a second error
        return False


def submit(kind: str, error: str, where: str = "", detail: str = "", *, wait: bool = False,
           force: bool = False, now: float | None = None) -> bool:
    """Send one report in the background when the owner allowed it (or `force`, for a one-off yes).
    True when it was let through (sent, or on its way)."""
    try:
        if not (force or enabled()):
            return False
        with _lock:
            if not _admit(signature(kind, f"{where}|{error}|{detail[-600:]}"), time.time() if now is None else now):
                return False
    except Exception:  # noqa: BLE001
        return False
    if wait:
        return _send_now(kind, error, where, detail)
    threading.Thread(target=_send_now, args=(kind, error, where, detail), name="auto-report", daemon=True).start()
    return True


# --- a crash of the last run, found at this start -------------------------------------------------- #
def _log_path():
    import engine

    return engine.RUNTIME_DIR / "crash.log"


def crashes_since(text: str, start: int) -> list[str]:
    """The crash records in crash.log text after byte offset `start`: each from its marker up to the
    next "--- … start" line (where the app was opened again)."""
    tail = text[start:] if 0 <= start <= len(text) else text
    out, current = [], None
    for line in tail.splitlines():
        if line.startswith("--- ") and " start v" in line:
            if current:
                out.append("\n".join(current))
            current = None
            continue
        if current is None and any(m in line for m in CRASH_MARKERS):
            current = [line]
        elif current is not None:
            current.append(line)
    if current:
        out.append("\n".join(current))
    return out


def last_run_crashes() -> list[str]:
    """Crash records written since the last look (the first look covers only this start's run,
    so an old log is never sent in bulk). Moves the mark to the end of the log."""
    path = _log_path()
    try:
        raw = path.read_bytes()
    except OSError:
        return []
    text = raw.decode("utf-8", "replace")
    st = _state()
    pos = st.get("log_pos")
    if not isinstance(pos, int) or pos > len(text):
        # first look (or the log was rotated): only the run that ended just before this start
        starts = [m.start() for m in re.finditer(r"^--- .* start v", text, re.M)]
        pos = starts[-2] if len(starts) >= 2 else len(text)
    found = crashes_since(text, pos)
    st["log_pos"] = len(text)
    _save_state(st)
    return found


def crash_summary(record: str) -> str:
    """One line for a crash: its kind and the deepest line of the app's own code in it."""
    first = record.splitlines()[0].strip() if record else "crash"
    own = [ln.strip() for ln in record.splitlines() if 'File "' in ln and ("app" in ln or "studio" in ln)]
    return f"{first} ({own[0]})" if own else first


def report_crashes(records: list[str], *, force: bool = False) -> int:
    """Send these crash records (owner allowed, or `force`). Returns how many went out."""
    return sum(1 for record in records
               if submit("crash", crash_summary(record), "the app closed unexpectedly", record, force=force))


# --- uncaught errors, as they happen --------------------------------------------------------------- #
def on_uncaught(text: str) -> None:
    """crash_log calls this with an uncaught error's traceback."""
    lines = [ln for ln in str(text).splitlines() if ln.strip()]
    error = lines[-1].strip() if lines else "uncaught error"
    submit("error", error, "uncaught error", text)


def install() -> None:
    """Listen to crash_log for uncaught errors. Safe to call more than once."""
    import crash_log

    crash_log.listen(on_uncaught)
