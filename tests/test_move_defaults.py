# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The default move: the same session in full unless the owner chose otherwise, followed by every
quick move; a move asked for while another runs waits its turn instead of being dropped; the move
settings and the autopilot are one click away from every menu that moves sessions."""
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
import studio_ui  # noqa: E402

APP = QApplication.instance() or QApplication([])


def sess(cli: str, title: str = "t"):
    return SimpleNamespace(cli_session_id=cli, title=title, source_key="A", source_name="A")


class DefaultModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.prefs: dict = {}
        for p in (mock.patch.object(studio_core, "get_studio_pref",
                                    lambda name, default=None: self.prefs.get(name, default)),
                  mock.patch.object(studio_core, "set_studio_pref",
                                    lambda name, value: self.prefs.__setitem__(name, value))):
            p.start()
            self.addCleanup(p.stop)

    def test_someone_who_never_chose_moves_the_same_session_in_full(self):
        self.assertEqual(studio_ui.saved_relay_mode(), ("same", None, None))
        self.prefs["relay_mode"] = 0                                     # a summary, chosen
        self.assertEqual(studio_ui.saved_relay_mode()[0], "compact")
        self.prefs["relay_mode"] = 99                                    # nonsense: back to the default
        self.assertEqual(studio_ui.saved_relay_mode(), ("same", None, None))

    def test_a_quick_move_goes_the_default_way(self):
        win = SimpleNamespace(queue_move_when_idle=mock.Mock(), _run_autopilot=mock.Mock())
        studio_ui.StudioWindow.move_by_default(win, sess("c1"), "B")
        win.queue_move_when_idle.assert_called_once()                     # in full: waits for an answer
        self.prefs["relay_mode"] = 1
        studio_ui.StudioWindow.move_by_default(win, sess("c2"), "B")
        self.assertEqual(win._run_autopilot.call_args.args[2], studio_ui.relay_modes()[1][1])

    def test_settings_open_straight_on_the_move_tab(self):
        import studio_dialogs

        dialog = studio_dialogs.SettingsDialog(None, open_page="relay")
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.tabs.currentIndex(), dialog._pages["relay"])
        self.assertEqual(dialog.relay_mode.currentData(), ("same", None, None))


class QueueTests(unittest.TestCase):
    def test_a_move_asked_for_during_another_waits_its_turn(self):
        win = SimpleNamespace(_autopilot_busy=True, _notify=mock.Mock())
        studio_ui.StudioWindow._run_autopilot(win, sess("c1", "First"), "B", ("same", None, None))
        studio_ui.StudioWindow._run_autopilot(win, sess("c1", "First"), "B", ("same", None, None))   # once
        studio_ui.StudioWindow._run_autopilot(win, sess("c2", "Second"), "C", ("same", None, None))
        self.assertEqual([(q[0].cli_session_id, q[1]) for q in win._move_queue], [("c1", "B"), ("c2", "C")])
        self.assertEqual(win._notify.call_count, 2)
        win._autopilot_busy = False
        win._run_autopilot = mock.Mock()
        with mock.patch.object(studio_ui.QTimer, "singleShot", lambda _ms, fn: fn()):
            studio_ui.StudioWindow._next_move(win)
        self.assertEqual(win._run_autopilot.call_args.args[:2][1], "B")
        self.assertEqual(len(win._move_queue), 1)


class MenuTests(unittest.TestCase):
    def test_the_autopilot_and_the_move_settings_in_one_menu(self):
        import glass
        import studio_features

        menu = glass.GlassMenu()
        self.addCleanup(menu.deleteLater)
        win = SimpleNamespace(_set_autopilot=mock.Mock(), _on_open_move_settings=mock.Mock())
        with mock.patch.object(studio_features, "autopilot_mode", return_value="ask"):
            studio_ui.StudioWindow.add_move_settings_menu(win, menu)
        texts = [a.text().strip("‫‬") for a in menu.actions()]
        self.assertEqual(texts[0], studio_ui.tr('الطيار الآلي: {0}', studio_ui.tr('يسألني')))
        self.assertEqual(texts[1], studio_ui.tr('إعدادات النقل…'))
        modes = [a for a in menu.actions()[0].menu().actions() if a.text() and a.isEnabled()]
        modes[2].trigger()
        win._set_autopilot.assert_called_once_with("auto")
        menu.actions()[1].trigger()
        win._on_open_move_settings.assert_called_once()


if __name__ == "__main__":
    unittest.main()
