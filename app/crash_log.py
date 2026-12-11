# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Write crashes and uncaught errors to data/crash.log.

The studio runs under pythonw, which has no console: without this a hard crash (an access
violation inside Qt) or an uncaught exception in a slot or thread leaves no trace at all.

    faulthandler      native crashes: the Python stack of every thread at the moment of the crash
    sys.excepthook    uncaught exceptions on the main thread (Qt slots end up here)
    threading         uncaught exceptions in worker threads
    Qt messages       qCritical / qFatal from Qt itself (warnings are left out: too noisy)

The log stays on this PC. It holds stack traces, not credentials; a cleaned part of it leaves only
in a problem report: on the owner's click, or by itself once the owner switched on automatic
reports (auto_report).
"""
from __future__ import annotations

import datetime
import faulthandler
import sys
import threading
import traceback
from pathlib import Path

MAX_BYTES = 1_000_000            # past this the log moves to crash.log.1 (one older copy is kept)

_file = None                     # kept open for faulthandler, which writes from a crashing process
_listeners: list = []            # called with an uncaught error's text (auto_report, when on)


def listen(fn) -> None:
    """Also hand every uncaught error's text to `fn` (errors raised in it are ignored)."""
    if fn not in _listeners:
        _listeners.append(fn)


def _tell(text: str) -> None:
    for fn in list(_listeners):
        try:
            fn(text)
        except Exception:  # noqa: BLE001 - a listener must never raise a second error
            pass


def _stamp() -> str:
    return datetime.datetime.now().isoformat(sep=" ", timespec="seconds")


def _write(text: str) -> None:
    if _file is None:
        return
    try:
        _file.write(text if text.endswith("\n") else text + "\n")
        _file.flush()
    except (OSError, ValueError):
        pass


def note(text: str) -> None:
    """One dated line in crash.log for something the owner may send us (never a credential)."""
    _write(f"--- {_stamp()} {text}")


def _rotate(path: Path) -> None:
    try:
        if path.stat().st_size > MAX_BYTES:
            path.replace(path.with_name(path.name + ".1"))
    except OSError:
        pass


def install(log_dir: Path, version: str = "") -> Path | None:
    """Start logging to log_dir/crash.log. Safe to call once; returns the log path or None."""
    global _file
    if _file is not None:
        return Path(_file.name)
    path = log_dir / "crash.log"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        _rotate(path)
        _file = open(path, "a", encoding="utf-8")
    except OSError:
        return None
    _write(f"--- {_stamp()} start v{version} (Python {sys.version.split()[0]}, {sys.platform})")
    faulthandler.enable(_file, all_threads=True)

    previous = sys.excepthook

    def excepthook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        _write(f"[{_stamp()}] uncaught error\n" + text)
        _tell(text)
        if previous not in (None, sys.__excepthook__):
            previous(exc_type, exc, tb)

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        name = getattr(args.thread, "name", "?")
        text = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        _write(f"[{_stamp()}] uncaught error in thread {name}\n" + text)
        _tell(text)

    sys.excepthook = excepthook
    threading.excepthook = thread_hook
    return path


def install_qt_handler() -> None:
    """Also log Qt's own critical and fatal messages. Call after PySide6 is importable."""
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except ImportError:
        return

    def handler(mode, context, message):
        if mode in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            where = f" ({context.file}:{context.line})" if context.file else ""
            _write(f"[{_stamp()}] Qt {'fatal' if mode == QtMsgType.QtFatalMsg else 'critical'}: {message}{where}")

    qInstallMessageHandler(handler)
