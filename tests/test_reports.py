# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Automatic error and crash reports (only when the owner said yes), a move of all sessions that
reads back what it wrote, and the two causes behind the bugs owners saw: the account read on a
Qt thread that crashed the app, and the running-windows check that needed PowerShell."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tests"))

import auto_report  # noqa: E402
import crash_log  # noqa: E402
import diagnostics  # noqa: E402
import engine  # noqa: E402
import i18n  # noqa: E402
import move_all  # noqa: E402
import studio_core  # noqa: E402
import test_move_all  # noqa: E402

cli = test_move_all.cli

DAY = 24 * 3600.0


class AutoReportTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sent: list = []
        for p in (mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "meta.json"),
                  mock.patch.object(engine, "RUNTIME_DIR", self.root),
                  mock.patch.object(auto_report, "_send_now",
                                    side_effect=lambda *a: self.sent.append(a) or True)):
            p.start()
            self.addCleanup(p.stop)

    def test_nothing_leaves_until_the_owner_says_yes(self):
        self.assertFalse(auto_report.answered())
        self.assertFalse(auto_report.submit("error", "boom", "x", wait=True))
        auto_report.set_enabled(False)
        self.assertTrue(auto_report.answered())
        self.assertFalse(auto_report.submit("error", "boom", "x", wait=True))
        self.assertEqual(self.sent, [])

    def test_a_yes_for_this_crash_only_sends_it_and_leaves_the_question_open(self):
        self.assertTrue(auto_report.submit("crash", "boom", "x", wait=True, force=True))
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(auto_report.answered())

    def test_the_same_error_once_a_week_and_a_few_a_day(self):
        auto_report.set_enabled(True)
        t = 1_800_000_000.0
        self.assertTrue(auto_report.submit("error", "KeyError: 'x' at 0x1F", "a", wait=True, now=t))
        self.assertFalse(auto_report.submit("error", "KeyError: 'x' at 0x2A", "a", wait=True, now=t + 60))
        self.assertTrue(auto_report.submit("error", "KeyError: 'x' at 0x2A", "a", wait=True, now=t + 8 * DAY))
        for n in range(auto_report.DAILY_LIMIT + 3):
            auto_report.submit("error", f"Error kind {'abcdefghijklmno'[n]}", "b", wait=True, now=t + 20 * DAY)
        sent_that_day = len(self.sent) - 2
        self.assertEqual(sent_that_day, auto_report.DAILY_LIMIT)

    def test_a_crash_of_the_last_run_is_found_once_at_the_next_start(self):
        log = self.root / "crash.log"
        log.write_text(
            "--- 2026-12-01 10:00:00 start v1.0.1 (Python 3.13.7, win32)\n"
            "Windows fatal exception: access violation\n\nCurrent thread 0x1 (most recent call first):\n"
            "  <no Python frame>\n"
            "--- 2026-12-12 09:00:00 start v1.0.12 (Python 3.13.7, win32)\n"
            "Windows fatal exception: access violation\n\nCurrent thread 0x2 (most recent call first):\n"
            '  File "C:\\x\\app\\studio_ui.py", line 9 in main\n'
            "--- 2026-12-12 10:00:00 start v1.0.13 (Python 3.13.7, win32)\n", encoding="utf-8")
        found = auto_report.last_run_crashes()
        self.assertEqual(len(found), 1)                     # the old crash of 1.0.1 is not sent in bulk
        self.assertIn("studio_ui.py", found[0])
        self.assertIn("access violation", auto_report.crash_summary(found[0]))
        self.assertEqual(auto_report.last_run_crashes(), [])          # looked at: not again
        with log.open("a", encoding="utf-8") as f:
            f.write("[2026-12-12 10:05:00] Qt fatal: Object destroyed while one of its QML signal handlers\n"
                    "--- 2026-12-12 10:06:00 start v1.0.13 (Python 3.13.7, win32)\n")
        self.assertEqual(len(auto_report.last_run_crashes()), 1)

    def test_an_uncaught_error_goes_out_by_itself_when_on(self):
        auto_report.set_enabled(True)
        with mock.patch.object(auto_report.threading, "Thread") as thread:
            auto_report.on_uncaught('Traceback (most recent call last):\n  File "x.py"\nZeroDivisionError: division by zero\n')
        kind, error, where, detail = thread.call_args.kwargs["args"]
        self.assertEqual((kind, error, where), ("error", "ZeroDivisionError: division by zero", "uncaught error"))

    def test_crash_log_hands_uncaught_errors_to_its_listeners(self):
        got: list = []
        crash_log.listen(got.append)
        self.addCleanup(lambda: crash_log._listeners.remove(got.append))
        crash_log.listen(lambda text: 1 / 0)                # a listener that fails changes nothing
        self.addCleanup(lambda: crash_log._listeners.pop())
        crash_log._tell("ValueError: x")
        self.assertEqual(got, ["ValueError: x"])

    def test_an_automatic_report_is_marked_as_one(self):
        self.assertTrue(diagnostics._summary("Cladx Switcher 1.0.13\nWindows 10", "crash").startswith(
            "**[crash] Cladx Switcher 1.0.13**"))
        self.assertTrue(diagnostics._summary("Cladx Switcher 1.0.13\nWindows 10").startswith("**Cladx Switcher"))


class MoveVerifyTests(test_move_all.MoveAllTests):
    """A move of all sessions reads back what it wrote, and says what did not land."""

    def setUp(self) -> None:
        super().setUp()
        conversation = self.root / "conv.jsonl"
        conversation.write_text("{}", encoding="utf-8")
        p = mock.patch.object(studio_core, "find_cli_jsonl_path", return_value=conversation)
        p.start()
        self.addCleanup(p.stop)

    def test_every_moved_session_is_found_in_place(self):
        res = move_all.run(move_all.plan("Work", "Dev", [self._session(1), self._session(2)], runs={}))
        self.assertEqual(sorted(res["verified"]), ["T1", "T2"])
        self.assertEqual(res["problems"], [])

    def test_what_did_not_land_is_named(self):
        sessions = [self._session(1), self._session(2), self._session(3)]
        res = move_all.run(move_all.plan("Work", "Dev", sessions, runs={}))
        self.assertEqual(len(res["verified"]), 3)
        (self.dst_dir / f"local_{cli(1)}.json").unlink()                       # gone from the list
        entry = self.dst_dir / f"local_{cli(2)}.json"
        entry.write_text(json.dumps({**json.loads(entry.read_text()), "effort": "low"}), encoding="utf-8")
        given = {cli(2): ("claude-opus-5", "xhigh")}
        with mock.patch.object(studio_core, "find_cli_jsonl_path",
                               side_effect=lambda c, cwd: None if c == cli(3) else self.root / "conv.jsonl"):
            checked = move_all.verify("Dev", sessions, given)
        self.assertEqual(checked["ok"], [])
        self.assertEqual([t for t, _ in checked["problems"]], ["T1", "T2", "T3"])
        whys = [why for _, why in checked["problems"]]
        self.assertEqual(whys, [i18n.tr('لا توجد في قائمة الحساب الهدف'), i18n.tr('الموديل أو الجهد لم يُحفظ'),
                                i18n.tr('ملف المحادثة غير موجود على الجهاز')])


for _name in dir(test_move_all.MoveAllTests):          # its own tests run in test_move_all
    if _name.startswith("test_"):
        setattr(MoveVerifyTests, _name, None)


class ProcessScanTests(unittest.TestCase):
    """Which Claude windows are open is read straight from Windows; PowerShell only as a fallback."""

    def test_read_natively_without_powershell(self):
        rows = [(11, 1, r"C:\c\claude.exe", r'"C:\c\claude.exe" --user-data-dir="D:\p\ClaudeProfiles\Work"')]
        with mock.patch("winproc.list_processes", return_value=rows), \
                mock.patch.object(engine.subprocess, "run") as powershell:
            found = engine._processes(engine.CLAUDE)
        powershell.assert_not_called()
        self.assertEqual(found, [(engine.CLAUDE, 11, rows[0][2], rows[0][3])])

    def test_a_command_line_windows_would_not_give_falls_back_to_powershell(self):
        rows = [(11, 1, r"C:\c\claude.exe", "")]
        out = mock.Mock(stdout='claude.exe|11|C:\\c\\claude.exe|"C:\\c\\claude.exe" --type=gpu\n')
        with mock.patch("winproc.list_processes", return_value=rows), \
                mock.patch.object(engine.subprocess, "run", return_value=out):
            found = engine._processes(engine.CLAUDE)
        self.assertEqual(found[0][3], '"C:\\c\\claude.exe" --type=gpu')

    def test_when_both_fail_the_owner_reads_it_in_their_language(self):
        import subprocess

        with mock.patch("winproc.list_processes", return_value=None), \
                mock.patch.object(engine.subprocess, "run", side_effect=subprocess.TimeoutExpired("powershell", 20)):
            with self.assertRaises(engine.ProcessScanFailed) as caught:
                engine._processes(engine.CLAUDE)
        self.assertEqual(str(caught.exception), i18n.tr('تعذر التحقق من نوافذ {0} المفتوحة. حاول مرة أخرى.', "Claude"))


class AccountReadThreadTests(unittest.TestCase):
    """The account read runs on a Python thread: the QThread made for every poll crashed the app."""

    def test_no_qthread_is_made_for_a_read(self):
        source = (ROOT / "app" / "studio_ui.py").read_text(encoding="utf-8")
        start = source.index("    def refresh_accounts(")
        body = source[start:source.index("    def _cleanup_refresh(", start)]
        self.assertNotIn("QThread", body)
        self.assertIn("threading.Thread(target=worker.run", body)

    def test_the_worker_says_it_ended_after_its_result(self):
        import studio_ui

        order: list = []
        worker = studio_ui.RefreshWorker(fetch_usage=False, use_disk_cache=True)
        worker.finished.connect(lambda *_: order.append("finished"))
        worker.failed.connect(lambda *_: order.append("failed"))
        worker.ended.connect(lambda: order.append("ended"))
        with mock.patch.object(studio_core, "list_account_snapshots", return_value=[]), \
                mock.patch.object(studio_core, "refresh_subscriptions"):
            t = threading.Thread(target=worker.run)
            t.start()
            t.join(5)
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        for _ in range(5):
            app.processEvents()
        self.assertEqual(order, ["finished", "ended"])


if __name__ == "__main__":
    unittest.main()
