# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The "move" button on each account's Claude window: it finds the session that window is on,
lists the other accounts with their 5-hour and weekly usage, and one click moves the session in
full (waiting for its answer if it is running)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import glass  # noqa: E402
import studio_core  # noqa: E402
import studio_features  # noqa: E402
import studio_ui  # noqa: E402
import window_badges  # noqa: E402

APP = QApplication.instance() or QApplication([])


def sess(cli, key="a", ts=1.0, title="Checkout", seen=0.0):
    return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="", org_uuid="",
                                        filename="f", file_path=Path("f"), cli_session_id=cli, title=title,
                                        cwd="C:/p", last_activity="", sort_ts=ts, focused_at=seen)


def snap(key, name, p5, p7, *, main=False):
    return SimpleNamespace(key=key, display_name=name, is_main=main, signed_in=True, running=True,
                           color_hex="#55AA77", rows=[("5h", p5, ""), ("7d", p7, "")])


class WhichSessionTest(unittest.TestCase):
    def test_the_answering_one_then_the_open_one_then_the_newest(self):
        sessions = [sess("old", ts=1), sess("new", ts=9), sess("open", ts=5), sess("busy", ts=2),
                    sess("elsewhere", key="b", ts=99)]
        runs = {"open": [studio_core.SessionRun("a", False)], "busy": [studio_core.SessionRun("a", True)],
                "elsewhere": [studio_core.SessionRun("b", True)]}
        got = studio_features.window_sessions(sessions, runs, "a", "a")
        self.assertEqual([(s.cli_session_id, busy) for s, busy in got],
                         [("busy", True), ("open", False), ("new", False), ("old", False)])

    def test_the_one_on_screen_comes_before_one_that_is_answering(self):
        sessions = [sess("busy", ts=9, seen=100.0), sess("screen", ts=1, seen=200.0), sess("open", ts=5, seen=50.0),
                    sess("elsewhere", key="b", seen=900.0)]
        runs = {"open": [studio_core.SessionRun("a", False)], "busy": [studio_core.SessionRun("a", True)]}
        got = studio_features.window_sessions(sessions, runs, "a", "a")
        self.assertEqual([(s.cli_session_id, busy) for s, busy in got],
                         [("screen", False), ("busy", True), ("open", False)])

    def test_the_stamp_is_read_from_the_entry(self):
        with tempfile.TemporaryDirectory() as d:
            for stamp, seen in ((1798077643000, 1798077643000.0), (None, 0.0), ("soon", 0.0)):
                path = Path(d) / "local_x.json"
                path.write_text(json.dumps({"cliSessionId": "x", "lastFocusedAt": stamp}), "utf-8")
                self.assertEqual(studio_core._read_entry_fields(path).focused, seen)

    def test_running_in_another_account_does_not_count(self):
        sessions = [sess("x", ts=1), sess("y", ts=2)]
        runs = {"x": [studio_core.SessionRun("b", True)]}
        got = studio_features.window_sessions(sessions, runs, "a", "a")
        self.assertEqual([(s.cli_session_id, busy) for s, busy in got], [("y", False), ("x", False)])


class MoveMenuTest(unittest.TestCase):
    def _win(self, snaps):
        win = SimpleNamespace(_snapshots=snaps, _run_autopilot=mock.Mock(), _on_open_relay=mock.Mock())
        win._move_targets = lambda key: studio_ui.StudioWindow._move_targets(win, key)
        win._add_target_actions = lambda *a, **k: studio_ui.StudioWindow._add_target_actions(win, *a, **k)
        win.add_move_settings_menu = mock.Mock()
        win.move_by_default = lambda s, k: win._run_autopilot(s, k, ("same", None, None))
        return win

    def _open(self, win, source, found):
        with mock.patch.object(studio_core, "relay_target_ready", return_value=True), \
                mock.patch.object(studio_ui, "_account_icon", return_value=QIcon()), \
                mock.patch.object(glass.GlassMenu, "popup"):
            studio_ui.StudioWindow._show_window_move_menu(win, source, found, QPoint())
        return {a.text().strip("‫‬"): a for a in win._window_menu.actions() if a.text()}   # minus the direction marks

    def test_every_other_account_with_its_5h_and_weekly_use_and_one_click_moves_in_full(self):
        source, home, full = snap("a", "Work", 90, 50), snap("b", "Home", 23, 86), snap("c", "Spare", 100, 40)
        win = self._win([source, home, full])
        items = self._open(win, source, [(sess("c1"), False)])
        home_item = next(a for t, a in items.items() if t.startswith("Home"))
        self.assertIn("5h 23%", home_item.text())
        self.assertIn("7d 86%", home_item.text())
        self.assertFalse(any(t.startswith("Work") for t in items))          # not the account it is in
        spare = next(a for t, a in items.items() if t.startswith("Spare"))
        self.assertFalse(spare.isEnabled())                                   # full: nothing to continue on
        home_item.trigger()
        win._run_autopilot.assert_called_once()
        moved, key, mode = win._run_autopilot.call_args[0]
        self.assertEqual((moved.cli_session_id, key, mode), ("c1", "b", ("same", None, None)))

    def test_a_move_that_waits_shows_where_it_goes_and_can_be_called_off(self):
        source, home = snap("a", "Work", 90, 50), snap("b", "Home", 23, 86)
        win = self._win([source, home])
        win._idle_moves = {"c1": (sess("c1"), "b", 0.0)}
        win._notify = mock.Mock()
        win._idle_timer = mock.Mock()
        win._cancel_idle_move = lambda c: studio_ui.StudioWindow._cancel_idle_move(win, c)
        items = self._open(win, source, [(sess("c1"), True)])
        line = next(a for t, a in items.items() if "Home" in t and not a.isEnabled() and not t.startswith("Home"))
        self.assertIn("Home", line.text())                                    # where it is waiting to go
        cancel = next(a for a in items.values() if a.isEnabled() and a.text() == studio_ui.tr('ألغِ هذا النقل'))
        cancel.trigger()
        self.assertEqual(win._idle_moves, {})
        self.assertTrue(win._notify.call_args.kwargs.get("always"))          # said even with notices off

    def test_an_account_with_no_session_offers_the_relay_window(self):
        source = snap("a", "Work", 10, 10)
        win = self._win([source, snap("b", "Home", 0, 0)])
        items = self._open(win, source, [])
        self.assertFalse(any(t.startswith("Home") for t in items))
        next(iter(items.values())).trigger()
        win._on_open_relay.assert_called_once()


class ButtonTest(unittest.TestCase):
    def test_the_button_takes_clicks_and_a_plain_name_tag_lets_them_through(self):
        button = window_badges.NameTag("Work", "#55AA77", show_name=False, movable=True)
        tag = window_badges.NameTag("Work", "#55AA77", show_name=True, movable=False)
        self.assertFalse(button.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertTrue(tag.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        both = window_badges.NameTag("Work", "#55AA77", show_name=True, movable=True)
        self.assertGreater(both.width(), button.width())                     # the name sits beside it
        for w in (button, tag, both):
            w.deleteLater()

    def test_a_click_names_the_account_of_that_window(self):
        moved = mock.Mock()
        badges = window_badges.WindowBadges(None, lambda: {"a": ("Work", "#55AA77")}, lambda: {}, on_move=moved)
        badges._keys[101] = "a"
        badges._clicked(101, QPoint(5, 5))
        moved.assert_called_once_with("a", QPoint(5, 5))

    def test_turning_both_off_removes_the_tags(self):
        badges = window_badges.WindowBadges(None, lambda: {}, lambda: {})
        with mock.patch.object(badges, "rescan"), mock.patch.object(window_badges.os, "name", "nt"):
            badges.configure(names=False, move=True)
            self.assertTrue(badges._scan.isActive())
            badges.configure(names=False, move=False)
            self.assertFalse(badges._scan.isActive())


if __name__ == "__main__":
    unittest.main()
