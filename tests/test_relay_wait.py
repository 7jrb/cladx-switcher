# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Moving the same session in full: autopilot follows the relay method the user picked, a session
that is answering waits instead of being summarised, and the corner card picks its account,
leaves by itself and stops its clock under the pointer."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtWidgets import QApplication  # noqa: E402

import studio_core  # noqa: E402
import studio_extras  # noqa: E402
import studio_ui  # noqa: E402

APP = QApplication.instance() or QApplication([])


def sess(cli="c1", key="a", title="Checkout"):
    return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="", org_uuid="",
                                        filename="f", file_path=Path("f"), cli_session_id=cli, title=title,
                                        cwd="C:/p", last_activity="", sort_ts=1)


class SavedModeTest(unittest.TestCase):
    def test_autopilot_uses_the_method_picked_in_the_relay_window(self):
        same = next(i for i, (_, data) in enumerate(studio_ui.relay_modes()) if data[0] == "same")
        with mock.patch.object(studio_core, "get_studio_pref", return_value=same):
            self.assertEqual(studio_ui.saved_relay_mode()[0], "same")
        with mock.patch.object(studio_core, "get_studio_pref", return_value=99):     # unknown: the first
            self.assertEqual(studio_ui.saved_relay_mode(), studio_ui.relay_modes()[0][1])


class WaitForTheAnswerTest(unittest.TestCase):
    def _win(self):
        return SimpleNamespace(_autopilot_busy=False, _move_when_idle=mock.Mock(), _snapshots=[])

    def test_an_answering_session_waits_instead_of_being_summarised(self):
        win = self._win()
        with mock.patch.object(studio_core, "session_runs", return_value=[studio_core.SessionRun("a", True)]), \
                mock.patch.object(studio_core, "busy_where", return_value="A"), \
                mock.patch.object(studio_core, "compact_relay_code_session") as compact, \
                mock.patch.object(studio_core, "resume_in_account") as resume:
            studio_ui.StudioWindow._run_autopilot(win, sess(), "b", ("same", None, None))
        win._move_when_idle.assert_called_once()
        self.assertEqual(win._move_when_idle.call_args[0][1:], ("b", "A"))
        compact.assert_not_called()
        resume.assert_not_called()
        self.assertFalse(win._autopilot_busy)

    def test_the_wait_moves_it_once_the_answer_ends(self):
        win = SimpleNamespace(_idle_checking=False, _autopilot_busy=False, _idle_timer=mock.Mock(),
                              _idle_moves={"c1": (sess(), "b", 0.0)}, _run_autopilot=mock.Mock(),
                              _notify=mock.Mock())
        win._idle_timer.isActive.return_value = True

        class Now:                       # runs the job at once, on this thread
            def __init__(self, _parent):
                self.done, self.failed = mock.Mock(), mock.Mock()

            def start(self, fn):
                self.done.connect.call_args[0][0](fn())

        with mock.patch.object(studio_ui, "_Job", Now), \
                mock.patch.object(studio_core, "running_sessions", return_value={}):
            studio_ui.StudioWindow._check_idle_moves(win)
        win._run_autopilot.assert_called_once()
        self.assertEqual(win._run_autopilot.call_args[0][1:], ("b", ("same", None, None)))
        self.assertEqual(win._idle_moves, {})
        win._idle_timer.stop.assert_called_once()


class CornerCardTest(unittest.TestCase):
    CHOICES = [("b", "Work  ·  20% 5h", None), ("c", "Home  ·  5% 5h", None)]

    def _toast(self, **kw):
        return studio_extras.AutopilotToast("Limit reached", "Checkout", "Main", "Work", "Move",
                                            target_key="b", choices=self.CHOICES, **kw)

    def test_the_move_goes_to_the_account_picked_on_the_card(self):
        toast = self._toast()
        got = []
        toast.accepted.connect(got.append)
        toast._set_target("c", "Home  ·  5% 5h")
        self.assertEqual(toast.target_name.text(), "Home")
        toast._accept()
        self.assertEqual(got, ["c"])

    def test_a_question_leaves_by_itself_after_its_time(self):
        toast = self._toast(linger=5)
        left = []
        toast.dismissed.connect(lambda: left.append(True))
        accepted = []
        toast.accepted.connect(accepted.append)
        self.assertTrue(toast.bar.isVisibleTo(toast))            # the time bar shows on a question too
        toast._spent = 5000
        toast._tick()
        self.assertEqual(left, [True])
        self.assertEqual(accepted, [])

    def test_the_clock_stops_under_the_pointer(self):
        toast = self._toast(linger=5)
        toast._resume()
        self.assertTrue(toast._timer.isActive())
        toast._pause()
        self.assertFalse(toast._timer.isActive())
        toast._spent = 4900                       # back from the pointer: still a moment to read it
        toast._resume()
        self.assertLessEqual(toast._spent, 5000 - toast._MIN_LEFT)
        toast._timer.stop()

    def test_a_countdown_moves_when_it_runs_out(self):
        toast = self._toast(seconds=5)
        got = []
        toast.accepted.connect(got.append)
        toast._spent = 5000
        toast._tick()
        self.assertEqual(got, ["b"])

    def test_one_account_only_is_not_a_menu(self):
        toast = studio_extras.AutopilotToast("t", "s", "Main", "Work", "Move", target_key="b",
                                             choices=[("b", "Work", None)])
        self.assertEqual(toast.target_btn.cursor().shape(), toast.cursor().shape())


if __name__ == "__main__":
    unittest.main()
