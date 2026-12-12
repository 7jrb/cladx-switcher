# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The "recent activity" button: the Code sessions worked on last, newest first, with where they
are and how long ago; a click opens the conversation inside its own account."""
from __future__ import annotations

import os
import re
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import glass  # noqa: E402
import i18n  # noqa: E402
import studio_core  # noqa: E402
import studio_features  # noqa: E402
import studio_ui  # noqa: E402

APP = QApplication.instance() or QApplication([])


def sess(cli, key="a", ts=1.0, title="Checkout"):
    return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="", org_uuid="",
                                        filename="f", file_path=Path("f"), cli_session_id=cli, title=title,
                                        cwd="C:/work/shop", last_activity="2026-12-08 10:00", sort_ts=ts)


class ListTest(unittest.TestCase):
    def test_newest_first_with_what_is_running(self):
        sessions = [sess("old", ts=1), sess("new", ts=9, key="b"), sess("mid", ts=5), sess("", ts=99)]
        runs = {"new": [studio_core.SessionRun("b", True)], "mid": [studio_core.SessionRun("a", False)]}
        got = studio_features.recent_activity(sessions, runs)
        self.assertEqual([(s.cli_session_id, st) for s, st in got], [("new", "busy"), ("mid", "open"), ("old", "")])

    def test_how_long_ago(self):
        with mock.patch.object(i18n, "current", return_value="en"):
            now = 1_000_000.0
            self.assertEqual(studio_features.since_text(now - 20, now), "now")
            self.assertEqual(studio_features.since_text(now - 600, now), "10 min ago")
            self.assertEqual(studio_features.since_text(now - 3 * 3600, now), "3 h ago")
            self.assertEqual(studio_features.since_text(now - 3600 - 23 * 60 - 10, now), "1 h 23 min ago")
            ts = now - 30 * 3600
            self.assertEqual(studio_features.since_text(ts, now),
                             "yesterday " + time.strftime("%H:%M", time.localtime(ts)))
            self.assertEqual(studio_features.since_text(now - 4 * 86400, now), "4 days ago")
            self.assertEqual(studio_features.since_text(0, now), "")


def _win(snaps):
    win = SimpleNamespace(_snapshots=snaps, _open_recent=mock.Mock(), _on_open_relay=mock.Mock())
    for name in ("_add_activity_items", "_add_history_options", "_add_session_menu", "_fill_session_menu",
                 "_add_target_actions", "_move_targets"):
        setattr(win, name, (lambda n: lambda *a, **k: getattr(studio_ui.StudioWindow, n)(win, *a, **k))(name))
    win._lazy = studio_ui.StudioWindow._lazy
    for name in ("_on_tidy_sessions", "add_move_settings_menu", "_reopen_history", "move_by_default", "_archive_picked",
                 "_add_rescue_action"):
        setattr(win, name, mock.Mock())
    return win


def _plain(text: str) -> str:
    return text.strip("‫‬")


def _go_on(row):
    """The first entry of a session's own menu: go on in its account."""
    row.menu().aboutToShow.emit()
    return next(a for a in row.menu().actions() if a.text() and a.isEnabled() and not a.menu())


class MenuTest(unittest.TestCase):
    def test_a_session_goes_on_in_its_own_account_from_its_menu(self):
        host = QWidget()
        snaps = [SimpleNamespace(key="a", display_name="Work", color_hex="#55AA77", is_main=False, running=True),
                 SimpleNamespace(key="b", display_name="Home", color_hex="#D97757", is_main=False, running=True)]
        win = _win(snaps)
        found = [(sess("c2", key="b", title="Fix login"), "busy"), (sess("c1", key="a"), "")]
        with mock.patch.object(studio_ui, "_account_icon", return_value=QIcon()),                 mock.patch.object(glass, "GlassMenu", side_effect=lambda _parent=None: _Menu(host)):
            studio_ui.StudioWindow._recent_activity_menu(win, found, QPoint())
            rows = [a for a in win._activity_menu.actions() if a.menu() and _plain(a.text()).startswith("Fix login")]
            first = rows[0]
            self.assertIn("Home", first.text())
            self.assertTrue(first.font().bold())                       # the one you were on last
            _go_on(first).trigger()
        win._open_recent.assert_called_once_with("b", "c2")

    def test_older_sessions_wait_behind_show_more(self):
        host = QWidget()
        win = _win([])
        found = [(sess(f"c{n}", ts=100 - n, title=f"S{n}"), "") for n in range(25)]
        with mock.patch.object(studio_ui, "_account_icon", return_value=QIcon()),                 mock.patch.object(glass, "GlassMenu", side_effect=lambda _parent=None: _Menu(host)),                 mock.patch.object(i18n, "current", return_value="en"):
            studio_ui.StudioWindow._recent_activity_menu(win, found, QPoint())

            def sessions(menu):
                return [_plain(a.text()).split("  ·  ")[0] for a in menu.actions()
                        if a.menu() is not None and re.match(r"S\d+  ", _plain(a.text()))]

            def more_of(menu):
                return next(a.menu() for a in menu.actions() if a.menu() is not None and a.text().startswith("Show more"))

            top = win._activity_menu
            self.assertEqual(sessions(top), [f"S{n}" for n in range(10)])
            more = more_of(top)
            self.assertEqual(more.title(), "Show more (12)")
            self.assertEqual(sessions(more), [f"S{n}" for n in range(10, 22)])
            last = more_of(more)
            self.assertEqual(last.title(), "Show more (3)")
            self.assertEqual(sessions(last), ["S22", "S23", "S24"])
            row = next(a for a in last.actions() if a.menu() is not None and _plain(a.text()).startswith("S24"))
            _go_on(row).trigger()
        win._open_recent.assert_called_once_with("a", "c24")


class SearchOpenTest(unittest.TestCase):
    """Conversation search: "Open session" (and a double click) opens the conversation itself in
    its account, not only the account."""

    def _dialog(self, picked):
        import studio_extras

        win = SimpleNamespace(_open_recent=mock.Mock(), _on_focus_or_launch=mock.Mock())
        dlg = SimpleNamespace(_win=win, _picked=lambda: picked, accept=mock.Mock())
        studio_extras.ConversationSearchDialog._on_open_session(dlg)
        return win, dlg

    def test_opens_the_conversation_in_its_account(self):
        win, dlg = self._dialog(sess("c9", key="b"))
        win._open_recent.assert_called_once_with("b", "c9")
        win._on_focus_or_launch.assert_not_called()
        dlg.accept.assert_called_once()

    def test_an_entry_without_a_conversation_opens_the_account(self):
        win, _ = self._dialog(sess("", key="b"))
        win._open_recent.assert_not_called()
        win._on_focus_or_launch.assert_called_once_with("b")

    def test_nothing_picked_does_nothing(self):
        win, dlg = self._dialog(None)
        win._open_recent.assert_not_called()
        dlg.accept.assert_not_called()

_REAL_MENU = glass.GlassMenu


class _Menu(_REAL_MENU):
    def popup(self, *_args):
        pass


if __name__ == "__main__":
    unittest.main()
