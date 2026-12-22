# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""A closed window is freed (motion_fx.run_dialog), and never while its background job still runs."""
from __future__ import annotations

import gc
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from PySide6.QtCore import QCoreApplication, QEvent, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QWidget
from shiboken6 import isValid

import claude_finder
import claude_update
import command_palette
import engine
import gpt_accounts
import gpt_move
import motion_fx
import studio_core
import studio_dialogs
import studio_extras
import studio_ui
import token_dialog
import token_usage
import usage
import warmup
import warmup_dialog

TIMES = 3
WIN = studio_ui.StudioWindow
TOKENS = {"cost": 0.0, "total": 0, "output": 0, "answers": 0, "input": 0, "cache_write": 0, "cache_read": 0}


class _Window(QWidget):
    """What the dialogs use of the main window."""

    def __init__(self, snapshots):
        super().__init__()
        self._snapshots = snapshots

    def _ensure_unlocked(self):
        return True

    def __getattr__(self, name):                 # every other action of the window does nothing here
        if name.startswith("__") or name in ("claude", "bridge", "claude_updater"):
            raise AttributeError(name)
        return lambda *_a, **_k: None


def _alive(cls) -> list:
    return [o for o in gc.get_objects() if type(o) is cls and isValid(o)]


class DialogsFreedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        snaps = [studio_core.AccountSnapshot(key=k, display_name=k, is_main=k == "Main", profile_dir=root / k,
                                             userdata_dir=root / k, color_hex="#2563EB", signed_in=True,
                                             rows=[("5h", 12.0, ""), ("7d", 8.0, "")]) for k in ("Main", "Work")]
        self.session = studio_core.CodeSessionEntry(
            source_key="Main", source_name="Main", account_uuid="", org_uuid="", filename="a.json",
            file_path=root / "a.json", cli_session_id="cli-1", title="t", cwd="C:/x", last_activity="")
        report = {"accounts": [], "other": dict(TOKENS), "all": dict(TOKENS)}
        self.errors: list = []
        for patch in (
                mock.patch.object(engine, "PROJECT_DIR", root), mock.patch.object(engine, "RUNTIME_DIR", root / "data"),
                mock.patch.object(engine, "STATE_FILE", root / "data" / "state.json"),
                mock.patch.object(engine, "PROFILES_DIR", root / "profiles"),
                mock.patch.object(engine, "_processes", return_value=[]),
                mock.patch.object(engine, "codex_main_home", return_value=root / "codex"),
                mock.patch.object(studio_core, "STUDIO_META_FILE", root / "data" / "studio_meta.json"),
                mock.patch.object(usage, "_CACHE_FILE", root / "data" / "usage_cache.json"),
                mock.patch.object(studio_core, "list_code_sessions", return_value=[self.session]),
                mock.patch.object(studio_core, "relay_target_ready", return_value=True),
                mock.patch.object(studio_core, "session_runs", return_value=[]),
                mock.patch.object(studio_core, "find_profile_windows", return_value={}),
                mock.patch.object(studio_core, "_account_pids", return_value=[]),
                mock.patch.object(gpt_accounts, "list_accounts", return_value=[]),
                mock.patch.object(gpt_move, "last_undoable", return_value=None),
                mock.patch.object(token_usage, "collect", return_value={}),
                mock.patch.object(token_usage, "summary", return_value=report),
                mock.patch.object(warmup, "task_status", return_value={"exists": False}),
                mock.patch.object(motion_fx, "FREE_RETRY_MS", 10),
                mock.patch.object(sys, "excepthook", lambda *a: self.errors.append(a)),
                mock.patch.object(threading, "excepthook", lambda a: self.errors.append(a))):
            patch.start()
            self.addCleanup(patch.stop)
        self.win = _Window(snaps)
        self.addCleanup(self.win.deleteLater)

    # --- helpers --- #
    def spin(self, until, what: str) -> None:
        deadline = time.monotonic() + 30           # only a broken run ever gets there
        while not until():
            self.assertLess(time.monotonic(), deadline, what)
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            gc.collect()
            time.sleep(0.002)

    def closing(self, opener, close=lambda d: d.reject()) -> list:
        """Run `opener` and close each window it opens as soon as it is up; the windows' classes."""
        seen: list = []
        timer = QTimer()

        def tick() -> None:
            top = QApplication.activeModalWidget()
            if top is not None and top.isVisible() and not getattr(top, "_fx_closing", False):
                seen.append(type(top))
                close(top)

        timer.timeout.connect(tick)
        timer.start(5)
        try:
            opener()
        finally:
            timer.stop()
        return seen

    def check(self, cls, opener) -> None:
        for moving in (True, False):
            with self.subTest(window=cls.__name__, animations=moving), \
                    mock.patch.object(motion_fx, "on", return_value=moving):
                others = _alive(cls)                       # what other test files left behind
                for _ in range(TIMES):
                    self.assertIn(cls, self.closing(opener))
                self.spin(lambda: all(any(o is x for x in others) for o in _alive(cls)), f"{cls.__name__} is still there after it was closed")
                self.assertEqual(self.errors, [])

    # --- every window --- #
    def test_every_window_is_freed_after_it_closes(self):
        import gpt_dialog

        win = self.win
        for cls, opener in (
                (studio_ui.AddAccountDialog, lambda: WIN._on_add_account(win)),
                (studio_ui.AddAccountDialog, lambda: WIN._on_signin_helper(win, "Work")),
                (studio_ui.SessionRelayDialog, lambda: WIN._on_open_relay(win)),
                (studio_dialogs.SettingsDialog, lambda: WIN._on_open_settings(win)),
                (studio_dialogs.UsageHistoryDialog, lambda: WIN._on_open_history(win)),
                (studio_extras.WelcomeGuide, lambda: WIN._on_open_guide(win)),
                (studio_extras.ConversationSearchDialog, lambda: WIN._on_open_search(win)),
                (studio_extras.SyncSetupDialog, lambda: WIN._on_open_sync(win)),
                (studio_extras.WorkModesDialog, lambda: WIN._on_open_modes(win)),
                (studio_extras.PinDialog, lambda: studio_extras.PinDialog.choose(win)),
                (token_dialog.TokenUsageDialog, lambda: WIN._on_open_tokens(win)),
                (token_dialog.TokenUsageDialog, lambda: token_dialog.open_for(win)),
                (warmup_dialog.WarmupDialog, lambda: WIN._on_open_warmup(win)),
                (gpt_dialog.GptAccountsDialog, lambda: WIN._on_open_gpt(win)),
                (gpt_dialog.GptMoveDialog, lambda: WIN._on_open_gpt_move(win)),
                (command_palette.CommandPalette, lambda: command_palette.run(win))):
            self.check(cls, opener)

    def test_boxes_are_freed(self):
        finder = SimpleNamespace(_win=self.win, missing=False, changed=mock.Mock(), install=mock.Mock(), pick=mock.Mock())
        updater = SimpleNamespace(_win=self.win, _looking=True)
        for opener in (lambda: studio_ui.warn(self.win, "a", "b"),
                       lambda: studio_ui.fail(self.win, "a", "b"),
                       lambda: studio_ui.ask(self.win, "a", "b", action="c"),
                       lambda: claude_finder.ClaudeFinder.prompt(finder),
                       lambda: claude_update.ClaudeUpdater._ask(updater, "1", "2", [], [])):
            self.check(motion_fx.BrandBox, opener)
        finder.install.assert_not_called()

    # --- results --- #
    def test_the_result_can_be_read_after_the_window_closed(self):
        ran = []
        commands = [command_palette.Command("a", lambda: ran.append(1), "")]
        for moving in (True, False):
            with mock.patch.object(motion_fx, "on", return_value=moving), \
                    mock.patch.object(command_palette, "build_commands", return_value=commands):
                self.closing(lambda: command_palette.run(self.win), close=lambda d: d._run_current())
                answer = []
                self.closing(lambda: answer.append(studio_ui.ask(self.win, "a", "b")),
                             close=lambda d: d.button(QMessageBox.StandardButton.Yes).click())
                self.assertEqual(answer, [QMessageBox.StandardButton.Yes])
        self.assertEqual(ran, [1, 1])

    # --- background jobs --- #
    def test_a_window_closed_during_its_job_waits_for_the_result(self):
        for how in ("done", "failed"):
            for moving in (True, False):
                with self.subTest(how=how, animations=moving), mock.patch.object(motion_fx, "on", return_value=moving):
                    self._close_during_a_move(how)

    def _close_during_a_move(self, how: str) -> None:
        go, got, warned = threading.Event(), [], []

        def slow():
            go.wait(30)
            if how == "failed":
                raise ValueError("no")
            return 7

        def close(dlg) -> None:
            dlg._run(slow, lambda result: got.append((result, isValid(dlg))))
            dlg.reject()

        with mock.patch.object(studio_ui, "warn", side_effect=lambda parent, *_a, **_k: warned.append(isValid(parent))), \
                mock.patch.object(studio_ui, "_report_error"):
            self.closing(lambda: WIN._on_open_relay(self.win), close=close)
            for _ in range(20):
                self.app.processEvents()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.assertEqual(len(_alive(studio_ui.SessionRelayDialog)), 1)      # its move is still going on
            go.set()
            self.spin(lambda: not _alive(studio_ui.SessionRelayDialog), "the window outlived its move")
        self.assertEqual((got, warned), ([(7, True)], []) if how == "done" else ([], [True]))
        self.assertIsNone(QApplication.overrideCursor())
        self.assertEqual(self.errors, [])

    def test_a_window_stays_while_a_box_shows_its_result(self):
        dlg = QDialog(self.win)
        box = QMessageBox(dlg)
        motion_fx.free_dialog(dlg)
        self.app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertTrue(isValid(dlg) and isValid(box))
        box.deleteLater()
        self.spin(lambda: not isValid(dlg), "the window stayed after its last box")

    def test_a_restart_that_fails_after_the_window_closed_still_says_so(self):
        reports, warned = [], []
        with mock.patch.object(studio_core, "restart_account_async",
                               side_effect=lambda _k, on_error=None, **_kw: reports.append(on_error) or True), \
                mock.patch.object(studio_ui, "warn", side_effect=lambda parent, *a: warned.append((parent, a[-1]))):
            self.closing(lambda: WIN._on_open_relay(self.win), close=lambda d: (
                studio_ui._restart_in_background(d, "Work"), d.reject()))
            self.spin(lambda: not _alive(studio_ui.SessionRelayDialog), "the relay window was kept")
            reports[0]("locked")
            self.spin(lambda: warned, "the error was lost")
        self.assertEqual(warned, [(self.win, "locked")])
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
