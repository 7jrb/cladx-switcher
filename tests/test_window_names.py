# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Each Claude window says which account it is: its name as the window title (so the taskbar,
Alt+Tab and the window switcher stop reading "Claude" everywhere), and Claude Desktop's own
nameless notice turned off while the studio sends its own."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import claude_notices  # noqa: E402
import window_titles  # noqa: E402


class _Desktop:
    """Window titles as Windows holds them, so `rename` can run off a real PC."""

    def __init__(self, titles: dict[int, str]):
        self.titles = dict(titles)
        self.writes: list[tuple[int, str]] = []

    def title_of(self, hwnd: int) -> str:
        return self.titles.get(int(hwnd), "")

    def set_title(self, hwnd: int, text: str) -> bool:
        if int(hwnd) not in self.titles:
            return False
        self.titles[int(hwnd)] = text
        self.writes.append((int(hwnd), text))
        return True

    def rename(self, windows, names, known=None):
        with mock.patch.object(window_titles, "title_of", self.title_of), \
                mock.patch.object(window_titles, "set_title", self.set_title), \
                mock.patch("window_badges.app_window", lambda hwnd: True):
            return window_titles.rename(windows, names, known or {})


class WindowTitleTests(unittest.TestCase):
    def test_each_window_takes_its_own_accounts_name(self):
        desk = _Desktop({11: "Claude", 22: "Claude"})
        before, titled = desk.rename({"work": [11], "mee6": [22]}, {"work": "Work", "mee6": "mee6"})
        self.assertEqual(desk.titles, {11: "Work", 22: "mee6"})
        self.assertEqual(before, {11: "Claude", 22: "Claude"})      # what Claude called them
        self.assertEqual(titled, {11, 22})

    def test_a_window_that_has_its_name_is_left_alone(self):
        desk = _Desktop({11: "Work"})
        before, titled = desk.rename({"work": [11]}, {"work": "Work"}, known={11: "Claude"})
        self.assertEqual((before, titled, desk.writes), ({}, {11}, []))

    def test_a_name_left_by_a_killed_run_can_still_be_undone(self):
        import engine

        desk = _Desktop({11: "Work"})                   # renamed before, never put back
        before, titled = desk.rename({"work": [11]}, {"work": "Work"})
        self.assertEqual((before, titled, desk.writes), ({11: engine.CLAUDE.display}, {11}, []))

    def test_claudes_title_is_remembered_once_and_not_overwritten(self):
        desk = _Desktop({11: "Claude"})
        desk.rename({"work": [11]}, {"work": "Work"})
        desk.titles[11] = "Claude"                                   # Claude re-titled its window
        before, titled = desk.rename({"work": [11]}, {"work": "Work"}, known={11: "Claude"})
        self.assertEqual((before, titled, desk.titles[11]), ({}, {11}, "Work"))

    def test_a_renamed_account_renames_its_window(self):
        desk = _Desktop({11: "Claude"})
        desk.rename({"work": [11]}, {"work": "Work"})
        desk.rename({"work": [11]}, {"work": "Daily"}, known={11: "Claude"})
        self.assertEqual(desk.titles[11], "Daily")

    def test_an_account_with_no_name_and_a_window_with_none_are_skipped(self):
        desk = _Desktop({11: "Claude", 22: ""})
        before, titled = desk.rename({"work": [11, 22], "ghost": [33]}, {"work": "Work", "ghost": ""})
        self.assertEqual((desk.titles[11], desk.titles[22], titled), ("Work", "", {11}))
        self.assertEqual(before, {11: "Claude"})

    def test_a_very_long_name_is_cut_to_fit_a_title(self):
        self.assertEqual(window_titles.shorten("  Work   account  "), "Work account")
        long = window_titles.shorten("n" * 200)
        self.assertEqual(len(long), window_titles.MAX_TITLE)
        self.assertTrue(long.endswith("…"))

    def test_an_account_named_after_an_address_does_not_put_it_in_the_title(self):
        # a window title is readable by every app on the PC, and shows in screenshots
        self.assertEqual(window_titles.shorten("someone@example.com"), "someone@…")
        desk = _Desktop({11: "Claude"})
        desk.rename({"a@b.com": [11]}, {"a@b.com": "a@b.com"})
        self.assertEqual(desk.titles[11], "a@…")


class ClaudeNoticeTests(unittest.TestCase):
    def _manifest(self, body: str) -> Path:
        folder = Path(tempfile.mkdtemp())
        (folder / "AppxManifest.xml").write_text(body, encoding="utf-8")
        return folder

    def test_the_app_id_comes_from_the_package_manifest(self):
        folder = self._manifest(
            '<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10">'
            '<Applications>'
            '<Application Id="MakeDataFolder" Executable="app\\resources\\claude-make-data-folder.exe"/>'
            '<Application Id="Claude" Executable="app\\Claude.exe"/>'
            '</Applications></Package>')
        self.assertEqual(claude_notices._manifest_app_id(folder, "claude.exe"), "Claude")

    def test_an_unreadable_manifest_names_nothing(self):
        self.assertEqual(claude_notices._manifest_app_id(Path(tempfile.mkdtemp()), "claude.exe"), "")

    def test_the_key_is_the_package_family_and_the_app_id(self):
        exe = Path(r"C:\Program Files\WindowsApps\Claude_18.3_x64__pzs8sxrjxfjjc\app\claude.exe")
        with mock.patch.object(claude_notices.engine, "find_app_exe", lambda app=None: exe), \
                mock.patch.object(claude_notices, "_manifest_app_id", lambda *_a: "Claude"):
            self.assertEqual(claude_notices._installed_aumid(), "Claude_pzs8sxrjxfjjc!Claude")

    def test_an_exe_outside_a_package_names_nothing(self):
        with mock.patch.object(claude_notices.engine, "find_app_exe",
                               lambda app=None: Path(r"C:\Tools\claude\claude.exe")):
            self.assertEqual(claude_notices._installed_aumid(), "")

    def test_every_key_it_writes_looks_like_an_app_id(self):
        for aumid in claude_notices.app_aumids():
            self.assertRegex(aumid, claude_notices._AUMID_RE)

    def test_it_follows_both_switches(self):
        import studio_core

        for done, mute, expected in ((True, True, True), (True, False, False),
                                     (False, True, False), (False, False, False)):
            prefs = {"session_done_notice": done, claude_notices.PREF: mute}
            with mock.patch.object(studio_core, "get_studio_pref", lambda name, default=None: prefs.get(name, default)):
                self.assertIs(claude_notices.wanted(), expected)

    def test_restoring_puts_back_what_windows_had_and_forgets_it(self):
        saved = {"Claude_x!Claude": None, "com.squirrel.Claude.Claude": 1}
        written: list[tuple] = []
        with mock.patch.object(claude_notices, "_saved", lambda: dict(saved)), \
                mock.patch.object(claude_notices, "_remember", lambda s: written.append(("left", s))), \
                mock.patch.object(claude_notices, "_write",
                                  lambda a, v: written.append((a, v)) or True):
            self.assertEqual(claude_notices.restore(), 2)
        self.assertIn(("Claude_x!Claude", None), written)             # Windows had no value of its own
        self.assertIn(("com.squirrel.Claude.Claude", 1), written)
        self.assertEqual(written[-1], ("left", {}))                   # nothing of ours is left muted

    def test_nothing_to_restore_writes_nothing(self):
        with mock.patch.object(claude_notices, "_saved", dict), \
                mock.patch.object(claude_notices, "_write", mock.Mock(side_effect=AssertionError)):
            self.assertEqual(claude_notices.restore(), 0)

    def test_muting_remembers_the_value_it_replaced(self):
        kept: dict = {}
        written: list[tuple] = []
        with mock.patch.object(claude_notices, "app_aumids", lambda app=None: ["Claude_x!Claude"]), \
                mock.patch.object(claude_notices, "_saved", lambda: dict(kept)), \
                mock.patch.object(claude_notices, "_remember", kept.update), \
                mock.patch.object(claude_notices, "_read", lambda a: 1), \
                mock.patch.object(claude_notices, "_write",
                                  lambda a, v: written.append((a, v)) or True):
            self.assertEqual(claude_notices.mute(), 1)
        self.assertEqual((written, kept), ([("Claude_x!Claude", 0)], {"Claude_x!Claude": 1}))


class SettingsSwitchTests(unittest.TestCase):
    """Both switches are in Settings and write their own preference, with no window behind them."""

    def test_the_switches_are_there_and_remember_their_answer(self):
        import studio_core
        import studio_dialogs
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])          # noqa: F841 - Qt needs one
        prefs: dict = {}
        with mock.patch.object(studio_core, "get_studio_pref",
                               lambda name, default=None: prefs.get(name, default)),                 mock.patch.object(studio_core, "set_studio_pref", lambda name, value: prefs.__setitem__(name, value)):
            dialog = studio_dialogs.SettingsDialog(None)
            self.addCleanup(dialog.close)
            self.assertTrue(dialog.title_names.isChecked())        # both on by default
            self.assertTrue(dialog.mute_claude.isChecked())
            dialog.title_names.setChecked(False)
            dialog.mute_claude.setChecked(False)
        self.assertEqual(prefs[window_titles.PREF], False)
        self.assertEqual(prefs[claude_notices.PREF], False)


if __name__ == "__main__":
    unittest.main()
