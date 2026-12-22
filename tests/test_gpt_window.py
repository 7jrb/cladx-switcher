# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The ChatGPT windows cost nothing once they are closed: no scan goes on behind them, the scan is not
on the UI thread, PowerShell is not started again and again, and menus and windows are freed."""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtCore import QCoreApplication, QEvent, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QWidget  # noqa: E402
from shiboken6 import isValid  # noqa: E402

import engine  # noqa: E402
import gpt_accounts as ga  # noqa: E402
import gpt_dialog  # noqa: E402
import motion_fx  # noqa: E402


class MissingChatGptTests(unittest.TestCase):
    """ChatGPT is not installed on this (pretended) PC."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.alias: Path | None = None
        self.now = 1000.0
        self.run = mock.Mock(return_value=mock.Mock(stdout=""))
        clock = mock.Mock(wraps=engine.time)
        clock.monotonic.side_effect = lambda: self.now
        for patch in (mock.patch.dict(engine._exe_cache, clear=True),
                      mock.patch.dict(engine._exe_missing, clear=True),
                      mock.patch.dict(os.environ, {"ProgramFiles": str(self.root), "LOCALAPPDATA": str(self.root)}),
                      mock.patch.object(engine, "custom_app_exe", return_value=None),
                      mock.patch.object(engine, "execution_alias", side_effect=lambda app=None: self.alias),
                      mock.patch.object(engine, "time", clock),
                      mock.patch.object(engine.subprocess, "run", self.run)):
            patch.start()
            self.addCleanup(patch.stop)

    def install(self) -> Path:
        exe = self.root / "pkg" / "app" / engine.CODEX.exe_name
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.run.return_value = mock.Mock(stdout=str(self.root / "pkg"))
        return exe

    def test_not_installed_is_remembered_for_a_while(self):
        for _ in range(5):
            self.assertIsNone(engine.find_app_exe(app=engine.CODEX))
        self.assertEqual(self.run.call_count, 1)
        exe = self.install()
        self.now += engine.EXE_MISSING_SECONDS + 1
        self.assertEqual(engine.find_app_exe(app=engine.CODEX), exe)

    def test_a_fresh_installation_is_noticed_at_once(self):
        for look in ("refresh", "forget", "alias"):
            with self.subTest(look):
                self.alias = None
                self.run.return_value = mock.Mock(stdout="")
                engine._exe_cache.clear()
                self.assertIsNone(engine.find_app_exe(refresh=True, app=engine.CODEX))
                exe = self.root / "pkg" / "app" / engine.CODEX.exe_name
                if not exe.exists():
                    self.install()
                self.run.return_value = mock.Mock(stdout=str(self.root / "pkg"))
                if look == "forget":
                    engine.forget_missing_exe(engine.CODEX)
                elif look == "alias":
                    self.alias = self.root / "chatgpt-desktop.exe"
                self.assertEqual(engine.find_app_exe(refresh=look == "refresh", app=engine.CODEX), exe)

    def test_claude_is_always_looked_up(self):
        for refresh in (False, False, True, True):
            self.assertIsNone(engine.find_app_exe(refresh=refresh, app=engine.CLAUDE))
        self.assertEqual(self.run.call_count, 4)


class WindowTests(unittest.TestCase):
    ANIMATED = False

    def setUp(self) -> None:
        wait = mock.patch.object(motion_fx, "FREE_RETRY_MS", 5)
        wait.start()
        self.addCleanup(wait.stop)
        self.app = QApplication.instance() or QApplication([])
        self.scans: list[threading.Thread] = []             # the thread of every list_accounts
        self.gate = threading.Event()                       # list_accounts waits here
        self.gate.set()
        self.accounts = [ga.GptAccount("Work", "Work", ROOT, False, True)]
        self.usage = mock.Mock(return_value={"rows": []})
        self.errors: list[str] = []
        self.parent = QWidget()
        self.addCleanup(self.parent.deleteLater)
        self.addCleanup(self.gate.set)
        for patch in (mock.patch.object(ga, "list_accounts", self.list_accounts),
                      mock.patch.object(ga, "fetch_usage", self.usage),
                      mock.patch.object(ga, "cached_usage", return_value=None),
                      mock.patch.object(ga, "duplicate_of", return_value=None),
                      mock.patch.object(ga, "full_access_default", return_value=False),
                      mock.patch.object(ga, "running", return_value={}),
                      mock.patch.object(gpt_dialog.gm, "list_projects", return_value=[]),
                      mock.patch.object(gpt_dialog.gm, "list_threads", return_value=[]),
                      mock.patch.object(gpt_dialog.gm, "last_undoable", return_value=None),
                      mock.patch.object(gpt_dialog.motion_fx, "on", return_value=self.ANIMATED),
                      mock.patch.object(threading, "excepthook", lambda a: self.errors.append(repr(a.exc_value))),
                      mock.patch.object(sys, "excepthook", lambda _t, v, _tb: self.errors.append(repr(v)))):
            patch.start()
            self.addCleanup(patch.stop)

    def list_accounts(self, **_kw):
        self.scans.append(threading.current_thread())
        self.gate.wait(20)
        return list(self.accounts)

    def until(self, ready, what: str = "") -> None:
        deadline = time.monotonic() + 20
        while not ready():
            self.assertLess(time.monotonic(), deadline, what or "never happened")
            self.app.processEvents()
            time.sleep(0.002)

    def settle(self) -> None:
        """Every deferred delete and queued signal that is due."""
        for _ in range(3):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def shown(self) -> gpt_dialog.GptAccountsDialog:
        dlg = gpt_dialog.GptAccountsDialog(self.parent)
        dlg.show()
        self.until(lambda: dlg._accounts and not dlg._scanning)
        return dlg

    def test_the_timer_runs_only_while_the_window_shows(self):
        for close in ("reject", "close", "hide"):
            with self.subTest(close):
                dlg = gpt_dialog.GptAccountsDialog(self.parent)
                self.assertFalse(dlg._timer.isActive())
                dlg.show()
                self.assertTrue(dlg._timer.isActive())
                getattr(dlg, close)()
                self.assertFalse(dlg._timer.isActive())     # at once, also while it fades out
                self.until(lambda: not dlg.isVisible() and not dlg._scanning)
                before = len(self.scans)
                dlg.refresh(fetch=True)                     # a delayed refresh of the closed window
                self.assertEqual(len(self.scans), before)
                dlg.show()
                self.assertTrue(dlg._timer.isActive())
                dlg.hide()
                self.until(lambda: not dlg._scanning)
                dlg.deleteLater()
                self.settle()
                dlg.refresh(fetch=True)                     # the same after it was freed
        self.assertEqual(self.errors, [])

    def test_accounts_are_read_in_one_worker_at_a_time(self):
        self.gate.clear()
        dlg = gpt_dialog.GptAccountsDialog(self.parent)
        dlg.show()                                          # returns while the scan still waits
        self.until(lambda: len(self.scans) == 1)
        for _ in range(4):
            dlg._timer.timeout.emit()
        dlg.refresh(fetch=True, force=True)
        self.assertEqual(len(self.scans), 1)
        self.gate.set()
        self.until(lambda: mock.call("Work", force=True) in self.usage.call_args_list)
        self.until(lambda: not dlg._scanning)
        self.assertEqual([a.key for a in dlg._accounts], ["Work"])
        self.assertNotIn(threading.main_thread(), self.scans)
        dlg.hide()

    def test_opening_and_refreshing_look_for_chatgpt_again(self):
        with mock.patch.object(engine, "forget_missing_exe") as forget:
            dlg = self.shown()
            self.assertEqual(forget.call_count, 1)
            dlg._timer.timeout.emit()
            self.until(lambda: not dlg._scanning)
            self.assertEqual(forget.call_count, 1)
            dlg._on_refresh()
            self.assertEqual(forget.call_count, 2)
            self.until(lambda: not dlg._scanning)
        dlg.hide()

    def test_freed_while_its_workers_still_run(self):
        self.gate.clear()
        dlg = gpt_dialog.GptAccountsDialog(self.parent)
        dlg.show()
        self.until(lambda: self.scans)
        closing = threading.Event()
        with mock.patch.object(ga, "close_account", side_effect=lambda _k: closing.wait(20)):
            threads = set(threading.enumerate())
            dlg._on_close("Work")
            threads = [*(set(threading.enumerate()) - threads), *self.scans]
            dlg.hide()
            dlg.deleteLater()
            self.settle()
            self.assertFalse(isValid(dlg))
            closing.set()
            self.gate.set()
            for thread in threads:
                thread.join(20)
        self.settle()
        self.assertEqual(self.errors, [])

    def test_the_more_menu_is_freed(self):
        dlg = self.shown()
        for _ in range(3):
            menus = []

            def dismiss() -> None:
                menu = QApplication.activePopupWidget()
                menus.append(menu)
                menu.close()

            QTimer.singleShot(0, dismiss)
            dlg._on_more("Work")
            self.settle()
            self.assertEqual(len(menus), 1)
            self.assertFalse(isValid(menus[0]))
        self.assertEqual(dlg.findChildren(QMenu), [])
        dlg.hide()

    def open_move(self, dlg, act) -> list:
        """Open the move window from the accounts window, act on it, and return [it]."""
        seen: list = []

        def go() -> None:
            moves = [w for w in dlg.findChildren(gpt_dialog.GptMoveDialog) if w.isVisible()]
            if not moves:
                QTimer.singleShot(1, go)
                return
            seen.append(moves[0])
            act(moves[0])

        QTimer.singleShot(0, go)
        dlg._open_move("Work")
        return seen

    def test_the_move_window_is_freed_and_the_timer_goes_on(self):
        dlg = self.shown()
        active = []
        move, = self.open_move(dlg, lambda w: (active.append(dlg._timer.isActive()), w.reject()))
        self.settle()
        self.assertEqual(active, [False])
        self.assertFalse(isValid(move))
        self.assertTrue(dlg._timer.isActive())
        self.until(lambda: not dlg._scanning)
        dlg.hide()
        self.assertEqual(self.errors, [])

    def test_closed_during_a_move_it_still_says_how_it_ended(self):
        for outcome in ("done", "failed"):
            with self.subTest(outcome):
                dlg = self.shown()
                finish = threading.Event()
                told = []

                def job(_progress):
                    finish.wait(20)
                    if outcome == "failed":
                        raise ga.GptError("no")
                    return 7

                def act(win) -> None:
                    win._start(job, lambda result: told.append((result, isValid(win))))
                    win.reject()

                ui = mock.Mock()
                ui.warn.side_effect = lambda parent, _title, text: told.append((text, isValid(parent)))
                with mock.patch.object(gpt_dialog, "_ui", return_value=ui):
                    move, = self.open_move(dlg, act)
                    dlg.hide()
                    self.until(lambda: not dlg._scanning)
                    motion_fx.free_dialog(dlg)              # the window that opened it closes too: both wait
                    self.settle()
                    self.assertTrue(isValid(dlg) and isValid(move))
                    self.assertFalse(move.isVisible())
                    finish.set()
                    self.until(lambda: told)
                self.assertEqual(told, [(7 if outcome == "done" else "no", True)])
                move._worker = None                         # what the real on_done does first
                self.until(lambda: self.settle() or not (isValid(move) or isValid(dlg)))
        self.assertEqual(self.errors, [])

    def test_the_result_is_there_after_exec(self):
        dlg = gpt_dialog.GptMoveDialog(self.parent)
        QTimer.singleShot(0, dlg.accept)
        self.assertEqual(motion_fx.run_dialog(dlg), 1)
        self.assertTrue(isValid(dlg))                       # freed by the event loop, not under the caller
        self.settle()
        self.assertFalse(isValid(dlg))


class AnimatedWindowTests(WindowTests):
    """The same with the fade-out, which closes the window a moment later."""
    ANIMATED = True


if __name__ == "__main__":
    unittest.main()
