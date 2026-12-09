# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""No Claude Desktop on this PC: the wider search (a chosen claude.exe, the pre-MSIX folder), and the
main window's install / locate / search again."""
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

from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import claude_finder  # noqa: E402
import engine  # noqa: E402
import i18n  # noqa: E402

APP = QApplication.instance() or QApplication([])


def desktop_exe(folder: Path) -> Path:
    """A folder shaped like Claude Desktop: claude.exe with resources\\app.asar next to it."""
    (folder / "resources").mkdir(parents=True)
    (folder / "resources" / "app.asar").write_bytes(b"asar")
    exe = folder / "claude.exe"
    exe.write_bytes(b"MZ")
    return exe


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        for patch in (mock.patch.object(engine, "STATE_FILE", self.root / "state.json"),
                      mock.patch.dict(engine._exe_cache, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_claude_code_is_not_claude_desktop(self):
        code = self.root / "bin" / "claude.exe"                  # Claude Code: same name, no app.asar
        code.parent.mkdir()
        code.write_bytes(b"MZ")
        self.assertFalse(engine.is_desktop_exe(code, engine.CLAUDE))
        self.assertTrue(engine.is_desktop_exe(desktop_exe(self.root / "desk"), engine.CLAUDE))
        with self.assertRaises(ValueError):
            engine.set_custom_app_exe(code, app=engine.CLAUDE)

    def test_a_chosen_exe_wins_without_asking_windows(self):
        exe = desktop_exe(self.root / "mine")
        engine.set_custom_app_exe(exe, app=engine.CLAUDE)
        with mock.patch.object(engine.subprocess, "run", side_effect=AssertionError("no Get-AppxPackage")):
            self.assertEqual(engine.find_app_exe(refresh=True, app=engine.CLAUDE), exe)
        engine.set_custom_app_exe(None, app=engine.CLAUDE)
        self.assertIsNone(engine.custom_app_exe(engine.CLAUDE))

    def test_a_chosen_exe_that_moved_away_is_ignored(self):
        exe = desktop_exe(self.root / "gone")
        engine.set_custom_app_exe(exe, app=engine.CLAUDE)
        (exe.parent / "resources" / "app.asar").unlink()
        self.assertIsNone(engine.custom_app_exe(engine.CLAUDE))

    def test_the_old_install_folder_is_found_newest_first(self):
        base = self.root / "local" / "AnthropicClaude"
        desktop_exe(base / "app-0.9.4")
        newest = desktop_exe(base / "app-0.10.2")
        (base / "app-0.11.0").mkdir()                           # an update left half-written: skipped
        nothing = mock.Mock(stdout="")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "local"),
                                          "ProgramFiles": str(self.root / "pf")}), \
             mock.patch.object(engine.subprocess, "run", return_value=nothing):
            found = engine.find_app_exe(refresh=True, app=engine.CLAUDE)
        self.assertEqual(found, newest)
        self.assertEqual(engine.app_version(found), "0.10.2")

    def test_not_found_says_so_in_the_app_language(self):
        err = engine.AppNotFound(engine.CLAUDE)
        self.assertIsInstance(err, RuntimeError)
        self.assertEqual(str(err), i18n.tr('لم يتم العثور على تطبيق Claude Desktop المثبت.'))


class FakeWindow(QObject):
    _version_ready = Signal(str)

    def __init__(self):
        super().__init__()
        self.status: list[str] = []
        self.versions: list[str] = []
        self._version_ready.connect(self.versions.append)

    def _set_status(self, text: str) -> None:
        self.status.append(text)


class FinderTests(unittest.TestCase):
    def setUp(self):
        self.win = FakeWindow()
        self.finder = claude_finder.ClaudeFinder(self.win)

    def tearDown(self):
        self.finder._timer.stop()

    def test_install_runs_winget_in_a_console_the_user_sees(self):
        with mock.patch.object(claude_finder.shutil, "which", return_value=r"C:\winget.exe"), \
             mock.patch.object(claude_finder.subprocess, "Popen") as popen:
            self.finder.install()
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[1:5], ["install", "--id", "Anthropic.Claude", "--exact"])
        self.assertNotIn("--accept-package-agreements", cmd)        # the user agrees in winget, not us
        self.assertEqual(popen.call_args.kwargs["creationflags"], claude_finder.CREATE_NEW_CONSOLE)
        self.assertTrue(self.finder.installing)
        self.assertTrue(self.finder._timer.isActive())

    def test_without_winget_the_download_page_opens(self):
        with mock.patch.object(claude_finder.shutil, "which", return_value=None), \
             mock.patch.object(claude_finder.QDesktopServices, "openUrl") as open_url:
            self.finder.install()
        self.assertEqual(open_url.call_args.args[0].toString(), claude_finder.DOWNLOAD_URL)
        self.assertTrue(self.finder.installing)

    def test_found_after_install_stops_looking_and_says_so(self):
        self.finder.missing, self.finder.installing = True, True
        self.finder._timer.start()
        self.finder._on_checked(Path(r"C:\x\Claude_1.2.3.0_x64__p\app\claude.exe"), False)
        self.assertFalse(self.finder.missing)
        self.assertFalse(self.finder.installing)
        self.assertFalse(self.finder._timer.isActive())
        self.assertEqual(self.win.versions[-1], "1.2.3.0")
        self.assertIn(i18n.tr('وجدنا Claude Desktop. يمكنك فتح حساباتك الآن.'), self.win.status)

    def test_winget_that_ended_without_claude_gives_up_after_a_grace(self):
        self.finder.installing = True
        self.finder._proc = mock.Mock(poll=mock.Mock(return_value=1))
        self.finder._on_checked(None, False)
        self.assertTrue(self.finder.installing)                   # Windows may still be registering it
        self.finder._exited_at -= claude_finder.EXIT_GRACE_S + 1
        self.finder._on_checked(None, False)
        self.assertFalse(self.finder.installing)
        self.assertTrue(self.finder.missing)
        self.assertEqual(self.win.versions[-1], i18n.tr('غير مثبت'))

    def test_search_again_reports_when_still_missing(self):
        self.finder._on_checked(None, True)
        self.assertEqual(self.win.status[-1], i18n.tr('ما زال Claude Desktop غير موجود.'))

    def test_a_wrong_file_is_refused_with_a_reason(self):
        tmp = Path(tempfile.mkdtemp())
        code = tmp / "claude.exe"
        code.write_bytes(b"MZ")
        with mock.patch.object(claude_finder.QFileDialog, "getOpenFileName", return_value=(str(code), "")), \
             mock.patch.object(engine, "STATE_FILE", tmp / "state.json"), \
             mock.patch("studio_ui.warn") as warn:
            self.finder.pick()
        warn.assert_called_once()
        self.assertFalse((tmp / "state.json").exists())


class LaunchTests(unittest.TestCase):
    def test_opening_an_account_without_claude_offers_install(self):
        import studio_ui

        win = mock.Mock(spec=["_ensure_unlocked", "_snapshots", "claude", "_set_status", "refresh_accounts",
                              "_claude_missing"])
        win._ensure_unlocked.return_value = True
        win._claude_missing = lambda: studio_ui.StudioWindow._claude_missing(win)
        with mock.patch.object(studio_ui.studio_core, "focus_or_launch_account",
                               side_effect=engine.AppNotFound(engine.CLAUDE)), \
             mock.patch.object(studio_ui, "fail") as fail:
            studio_ui.StudioWindow._on_focus_or_launch(win, "WORK")
        win.claude.prompt.assert_called_once()
        fail.assert_not_called()


if __name__ == "__main__":
    unittest.main()
