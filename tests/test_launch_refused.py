# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Windows refusing to start claude.exe ([WinError 5]) is retried on Claude's current location and
otherwise explained; and the update check reaches an app that stays in the tray for days."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import engine  # noqa: E402
import i18n  # noqa: E402


def denied(*_a, **_k):
    raise PermissionError(13, "Access is denied")


class LaunchRefusedTests(unittest.TestCase):
    def setUp(self):
        engine._last_launch_note = ""

    def test_a_refusal_tried_again_and_again_is_written_once(self):
        notes = []
        with mock.patch("crash_log.note", side_effect=notes.append):
            for text in ("a", "a", "a", "b", "a"):
                engine._log_launch(text)
        self.assertEqual(notes, ["a", "b", "a"])

    def test_a_stale_location_is_looked_up_again_and_tried_once_more(self):
        calls = []

        def spawn(args, env=None):
            calls.append(args[0])
            if args[0] == "C:/old/claude.exe":
                raise PermissionError(13, "Access is denied")

        with mock.patch.object(engine.detached, "spawn", side_effect=spawn), \
                mock.patch.object(engine, "find_app_exe", return_value=Path("C:/new/claude.exe")) as find:
            engine.spawn_app(["C:/old/claude.exe", "--user-data-dir=D:/p"], {"A": "1"})
        self.assertEqual(calls, ["C:/old/claude.exe", str(Path("C:/new/claude.exe"))])
        self.assertTrue(find.call_args.kwargs["refresh"])

    def test_a_lasting_refusal_says_what_to_do_and_is_logged(self):
        notes = []
        with mock.patch.object(engine.detached, "spawn", side_effect=denied), \
                mock.patch.object(engine, "find_app_exe", return_value=Path("C:/old/claude.exe")), \
                mock.patch("crash_log.note", side_effect=notes.append):
            with self.assertRaises(engine.AppLaunchDenied) as ctx:
                engine.spawn_app(["C:/old/claude.exe"])
        before = i18n.current()
        self.addCleanup(i18n.set_language, before, persist=False)     # other tests read the Arabic text
        i18n.set_language("en", persist=False)
        self.assertIn("Start menu", str(ctx.exception))
        self.assertNotIn("WinError", str(ctx.exception))
        self.assertTrue(notes and "claude.exe" in notes[0])

    def test_a_refused_exe_falls_back_to_the_package_alias_and_sticks_to_it(self):
        engine._via_alias.discard("claude")
        self.addCleanup(engine._via_alias.discard, "claude")
        alias = Path("C:/Users/u/AppData/Local/Microsoft/WindowsApps/claude-desktop.exe")
        calls = []

        def spawn(args, env=None):
            calls.append(args[0])
            if args[0] != str(alias):
                raise PermissionError(13, "Access is denied")

        with mock.patch.object(engine.detached, "spawn", side_effect=spawn),                 mock.patch.object(engine, "find_app_exe", return_value=Path("C:/new/claude.exe")),                 mock.patch.object(engine, "execution_alias", return_value=alias),                 mock.patch("crash_log.note"):
            engine.spawn_app(["C:/old/claude.exe", "--user-data-dir=D:/p"], {"LOCALAPPDATA": "D:/p/.l"}, engine.CLAUDE)
            self.assertEqual(calls, ["C:/old/claude.exe", str(Path("C:/new/claude.exe")), str(alias)])
            calls.clear()
            engine.spawn_app(["C:/old/claude.exe", "--user-data-dir=D:/q"], None, engine.CLAUDE)
        self.assertEqual(calls, [str(alias)])                              # the session goes straight to it

    def test_an_app_that_needs_its_package_starts_by_the_alias_first(self):
        alias, calls = Path("C:/Users/u/AppData/Local/Microsoft/WindowsApps/chatgpt-desktop.exe"), []
        with mock.patch.object(engine.detached, "spawn", side_effect=lambda args, env=None: calls.append(args)), \
                mock.patch.object(engine, "execution_alias", return_value=alias) as found:
            engine.spawn_app(["C:/x/ChatGPT.exe", "--user-data-dir=D:/p"], {}, engine.CODEX, as_package=True)
            found.return_value = None                  # its alias is off in Windows' settings: by its path
            engine.spawn_app(["C:/x/ChatGPT.exe"], {}, engine.CODEX, as_package=True)
        self.assertEqual(calls, [[str(alias), "--user-data-dir=D:/p"], ["C:/x/ChatGPT.exe"]])

    def test_a_damaged_or_stuck_claude_says_restart_then_repair(self):
        before = i18n.current()
        self.addCleanup(i18n.set_language, before, persist=False)
        i18n.set_language("en", persist=False)
        for code in (32, 15612):
            error, notes = OSError(22, "The application cannot be started", None, code), []
            with self.subTest(code=code), mock.patch.object(engine.detached, "spawn", side_effect=error), \
                    mock.patch.object(engine, "find_app_exe", return_value=Path("C:/old/claude.exe")), \
                    mock.patch.object(engine, "execution_alias", return_value=None), \
                    mock.patch("crash_log.note", side_effect=notes.append):
                with self.assertRaises(engine.AppLaunchDenied) as ctx:
                    engine.spawn_app(["C:/old/claude.exe"], None, engine.CLAUDE)
                self.assertIn("press Repair, not Reset", str(ctx.exception))
                self.assertNotIn("WinError", str(ctx.exception))
                self.assertIn(str(code), notes[0])                # the report still names the real error

    def test_a_half_updated_claude_says_close_its_windows_never_repair(self):
        before = i18n.current()
        self.addCleanup(i18n.set_language, before, persist=False)
        i18n.set_language("en", persist=False)
        error, notes = OSError(22, "currently updating", None, 15616), []
        with mock.patch.object(engine.detached, "spawn", side_effect=error), \
                mock.patch.object(engine, "find_app_exe", return_value=Path("C:/new/claude.exe")), \
                mock.patch.object(engine, "execution_alias", return_value=None), \
                mock.patch("crash_log.note", side_effect=notes.append):
            with self.assertRaises(engine.AppLaunchDenied) as ctx:
                engine.spawn_app(["C:/old/claude.exe"], None, engine.CLAUDE)
        self.assertTrue(ctx.exception.updating)
        self.assertIn("every Claude window is closed", str(ctx.exception))
        self.assertNotIn("Repair", str(ctx.exception))
        self.assertIn("15616", notes[0])

    def test_a_damaged_chatgpt_never_gets_advice_about_claude(self):
        with mock.patch.object(engine.detached, "spawn", side_effect=OSError(22, "x", None, 15612)), \
                mock.patch.object(engine, "execution_alias", return_value=None):
            with self.assertRaises(OSError):
                engine.spawn_app(["C:/x/ChatGPT.exe"], {}, engine.CODEX)

    def test_other_errors_are_not_hidden(self):
        with mock.patch.object(engine.detached, "spawn", side_effect=FileNotFoundError(2, "gone")):
            with self.assertRaises(FileNotFoundError):
                engine.spawn_app(["C:/x/claude.exe"])

    def test_the_newest_package_folder_wins_by_number_not_by_text(self):
        root = Path(tempfile.mkdtemp())
        for ver in ("9.1.0.0", "18.35363.0.0"):
            exe = root / "WindowsApps" / f"Claude_{ver}_x64__{engine.CLAUDE.publisher_hash}" / "app" / "claude.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"")
        with mock.patch.dict(os.environ, {"ProgramFiles": str(root)}), \
                mock.patch.object(engine.subprocess, "run", return_value=SimpleNamespace(stdout="")), \
                mock.patch.object(engine, "custom_app_exe", return_value=None):
            found = engine.find_app_exe(refresh=True, app=engine.CLAUDE)
        self.assertIn("18.35363", str(found))


class UpdateCheckTests(unittest.TestCase):
    def test_the_tray_app_asks_again_once_a_day_and_a_click_asks_now(self):
        import studio_core
        import studio_ui

        win = SimpleNamespace(_update_found=mock.Mock(), _update_gone=mock.Mock(), _update_none=mock.Mock())
        prefs = {"update_last_check": time.time() - 3600}
        started = []
        with mock.patch.object(studio_core, "get_studio_pref", lambda k, d=None: prefs.get(k, d)), \
                mock.patch.object(studio_core, "set_studio_pref", lambda k, v: prefs.__setitem__(k, v)), \
                mock.patch.object(studio_ui.threading, "Thread", lambda target, daemon: SimpleNamespace(start=lambda: started.append(target))):
            studio_ui.StudioWindow._check_for_update(win)                 # an hour after the last: not yet
            self.assertEqual(started, [])
            studio_ui.StudioWindow._check_for_update(win, now=True)       # a click: at once
            self.assertEqual(len(started), 1)
            prefs["update_last_check"] = time.time() - 25 * 3600
            studio_ui.StudioWindow._check_for_update(win)                 # a day later, by the timer
            self.assertEqual(len(started), 2)
        self.assertLessEqual(studio_ui.UPDATE_POLL_MS, 6 * 3600 * 1000)


if __name__ == "__main__":
    unittest.main()
