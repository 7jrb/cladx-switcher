# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""While Claude Desktop is being updated, nothing opens it and no session is moved.

Windows replaces Claude's package only while no Claude is running. A window opened from the old
version in the middle of that (a move, the autopilot, a click) can leave the update waiting for a
long time and then failing. So the update (claude_update) takes a hold first:

  * engine.spawn_app refuses to start Claude while it lasts, in every process of the app: the studio,
    `cladx` and the shortcuts all read the same small file in data/;
  * moves and restarts (@guarded) refuse at their start, before they have written or closed anything;
    one already under way is allowed to finish, and the update waits for it (wait_idle).

A hold ends with the process that took it, so a crash or a restart of the PC never leaves the
accounts locked.
"""
from __future__ import annotations

import functools
import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

MAX_AGE = 2 * 3600.0           # a hold older than this is ignored, whatever its process does

_lock = threading.Condition()
_working = 0                   # guarded operations running in this process
_local = threading.local()     # .depth: how many of them this thread is inside


class ClaudeUpdating(RuntimeError):
    """Claude Desktop is being updated right now: try again in a moment."""

    def __str__(self) -> str:
        from i18n import tr

        return tr('يُحدَّث Claude الآن. جرّب مرة ثانية بعد أن ينتهي التحديث.')


def _file() -> Path:
    import engine

    return engine.RUNTIME_DIR / "claude_update.hold"


def _alive(pid: int) -> bool:
    if pid == os.getpid():
        return True
    import studio_core

    return studio_core._pid_alive(pid)


def held() -> bool:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        pid, at = int(data["pid"]), float(data["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return 0 <= time.time() - at < MAX_AGE and _alive(pid)


def check() -> None:
    """Raise ClaudeUpdating during an update, unless this thread was already at work when it began."""
    if not getattr(_local, "depth", 0) and held():
        raise ClaudeUpdating()


def begin() -> None:
    import engine

    if held():
        raise ClaudeUpdating()
    _file().parent.mkdir(parents=True, exist_ok=True)
    engine._write_atomic(_file(), json.dumps({"pid": os.getpid(), "at": time.time()}).encode("utf-8"))


def end() -> None:
    try:
        _file().unlink()
    except OSError:
        pass


@contextmanager
def work():
    """Around an operation that opens or closes Claude windows, or writes session files."""
    global _working
    with _lock:                       # counted before the check: wait_idle can never miss it
        _working += 1
    try:
        check()
        _local.depth = getattr(_local, "depth", 0) + 1
        try:
            yield
        finally:
            _local.depth -= 1
    finally:
        with _lock:
            _working -= 1
            _lock.notify_all()


def guarded(fn):
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with work():
            return fn(*args, **kwargs)

    return run


def wait_idle(timeout: float) -> bool:
    """Wait for this process's moves and restarts that began before the hold. False when one of them
    is still running after `timeout` seconds."""
    with _lock:
        return _lock.wait_for(lambda: _working == 0, timeout)
