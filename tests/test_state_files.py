# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The files the app reads, changes and writes back whole (the settings, state.json, the usage
history): a read that fails never ends in a save that drops everything else in them."""
from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
import types
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import engine  # noqa: E402
import studio_core  # noqa: E402
import usage_history  # noqa: E402

BLANK = bytes(400)               # what a power cut leaves of a file that was being written
SAVED = {"aliases": {"Work": "Office"}, "relay_log": [{"title": "t", "ts": 1.0}],
         "prefs": {"relay_archive_default_v2": True, "relay_archive_source": False}}


class _HeldFile:
    """The file open without sharing, the way an antivirus or a backup holds one for a moment."""

    def __init__(self, path: Path):
        create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
        create.restype = wintypes.HANDLE
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                           wintypes.DWORD, wintypes.HANDLE]
        self.handle = create(str(path), 0x80000000, 0, None, 3, 0x80, None)      # GENERIC_READ, no sharing
        if self.handle in (None, ctypes.c_void_p(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())

    def release(self, *_args) -> None:
        if self.handle:
            ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(self.handle))
            self.handle = None


class StateFileTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.meta = self.data / "studio_meta.json"
        self.history = self.data / "usage_history.json"
        for p in (mock.patch.object(studio_core, "STUDIO_META_FILE", self.meta),
                  mock.patch.object(engine, "STATE_FILE", self.data / "state.json"),
                  mock.patch.object(usage_history, "HISTORY_FILE", self.history)):
            p.start()
            self.addCleanup(p.stop)

    def _held(self, path: Path) -> _HeldFile:
        held = _HeldFile(path)
        self.addCleanup(held.release)
        return held

    def _on_disk(self) -> dict:
        return json.loads(self.meta.read_text(encoding="utf-8"))

    def test_settings_held_for_a_moment_keep_everything_when_one_is_saved(self) -> None:
        studio_core.save_studio_meta(SAVED)
        held = self._held(self.meta)
        with mock.patch.object(engine.time, "sleep", side_effect=held.release):      # let go while it waits
            studio_core.set_profile_note("Work", "client")
        self.assertEqual(self._on_disk(), {**SAVED, "notes": {"Work": "client"}})

    def test_settings_that_stay_held_fail_that_save_only(self) -> None:
        studio_core.save_studio_meta(SAVED)
        held = self._held(self.meta)
        with mock.patch.object(engine.time, "sleep"):
            with self.assertRaises(OSError):
                studio_core.set_profile_note("Work", "client")
            self.assertEqual(studio_core.get_profile_alias("Work"), "Office")        # shown from the good copy
        held.release()
        self.assertEqual(self._on_disk(), SAVED)

    def test_a_look_at_held_settings_hardly_waits(self) -> None:
        studio_core.save_studio_meta(SAVED)
        self._held(self.meta)
        with mock.patch.object(engine.time, "sleep") as sleep:                       # the UI thread looks too
            self.assertEqual(studio_core.load_studio_meta(), SAVED)
        self.assertLessEqual(sum(c.args[0] for c in sleep.call_args_list), 0.02)

    def test_damaged_settings_go_on_from_the_last_good_copy(self) -> None:
        studio_core.save_studio_meta(SAVED)
        self.meta.write_bytes(BLANK)
        self.assertEqual(studio_core.get_profile_alias("Work"), "Office")
        studio_core.set_profile_note("Work", "client")
        self.assertEqual(self._on_disk(), {**SAVED, "notes": {"Work": "client"}})
        self.assertEqual(self.meta.with_suffix(".damaged").read_bytes(), BLANK)      # kept, not thrown away

    def test_damaged_settings_with_no_good_copy_are_kept_aside(self) -> None:
        self.meta.write_bytes(b'{"aliases": {"Work": "Off')
        studio_core.set_profile_note("Work", "client")
        self.assertEqual(self._on_disk(), {"notes": {"Work": "client"}})
        self.assertEqual(self.meta.with_suffix(".damaged").read_bytes(), b'{"aliases": {"Work": "Off')

    def test_a_new_install_starts_empty(self) -> None:
        self.assertEqual(studio_core.load_studio_meta(), {})
        studio_core.set_profile_note("Work", "client")
        self.assertEqual(self._on_disk(), {"notes": {"Work": "client"}})

    def test_the_good_copy_is_written_now_and_then_not_on_every_save(self) -> None:
        backup = self.meta.with_suffix(".bak")
        studio_core.set_profile_note("Work", "one")
        first = backup.read_bytes()
        studio_core.set_profile_note("Work", "two")
        self.assertEqual(backup.read_bytes(), first)
        old = backup.stat().st_mtime - engine.BACKUP_EVERY - 60
        os.utime(backup, (old, old))
        studio_core.set_profile_note("Work", "three")
        self.assertEqual(backup.read_bytes(), self.meta.read_bytes())

    def test_a_lost_read_never_switches_archiving_back_on(self) -> None:
        studio_core.save_studio_meta(SAVED)                                          # the owner has it off
        self.meta.with_suffix(".bak").unlink(missing_ok=True)
        with mock.patch.object(studio_core, "load_studio_meta", return_value={}):
            self.assertIs(studio_core.archive_on_move(), False)
        self.assertEqual(self._on_disk(), SAVED)
        self._held(self.meta)
        with mock.patch.object(engine.time, "sleep"):
            self.assertIs(studio_core.archive_on_move(), False)                      # not known: nothing archived

    def test_state_json_keeps_the_claude_the_user_located(self) -> None:
        engine._save_state({"claude_exe_path": "D:\\Claude\\claude.exe"})
        engine.STATE_FILE.write_bytes(BLANK)
        engine.set_usage_view("hidden")
        self.assertEqual(engine._load_state(), {"claude_exe_path": "D:\\Claude\\claude.exe", "usage_view": "hidden"})

    def test_the_usage_history_outlives_a_lost_read_and_is_cleared_whole(self) -> None:
        def reading(pct: float):
            return [types.SimpleNamespace(key="Work", rows=[("7d", pct, "")], usage_fetched=True)]

        usage_history.record(reading(10.0), now=1_800_000_000)
        held = self._held(self.history)
        with mock.patch.object(engine.time, "sleep", side_effect=held.release):
            usage_history.record(reading(15.0), now=1_800_086_400)
        self.assertEqual(len(usage_history.load()["Work"]["days"]), 2)
        self.history.write_bytes(BLANK)
        usage_history.record(reading(20.0), now=1_800_172_800)
        self.assertEqual(len(usage_history.load()["Work"]["days"]), 2)               # the first day, and today
        usage_history.clear()
        self.assertEqual(sorted(p.name for p in self.data.glob("usage_history.*")), [])


if __name__ == "__main__":
    unittest.main()
