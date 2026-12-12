# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The main window's "today" row, drag-and-drop moves, renewal reminders, the move offer before a
limit, the Ctrl+K palette and `cladx parallel`'s plan."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

import cladx  # noqa: E402
import command_palette  # noqa: E402
import studio_core  # noqa: E402
import studio_features  # noqa: E402
import studio_quick  # noqa: E402
import studio_ui  # noqa: E402

APP = QApplication.instance() or QApplication([])
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc).timestamp()


def iso_in(hours: float) -> str:
    return datetime.fromtimestamp(NOW + hours * 3600, tz=timezone.utc).isoformat()


def snap(key, five=None, seven=None, *, signed_in=True, main=False, reset5="", reset7=""):
    rows = []
    if five is not None:
        rows.append(("5h", five, reset5))
    if seven is not None:
        rows.append(("7d", seven, reset7))
    return studio_core.AccountSnapshot(key=key, display_name=key.title(), is_main=main, profile_dir=None,
                                       userdata_dir=None, color_hex="#336699", signed_in=signed_in, rows=rows)


def sess(cli, key, ts, title="t", cwd="C:/p"):
    return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="", org_uuid="",
                                        filename="f", file_path=Path("f"), cli_session_id=cli, title=title,
                                        cwd=cwd, last_activity="", sort_ts=ts)


class TodayRowTest(unittest.TestCase):
    def test_recent_sessions_newest_first_skip_gone_and_cap(self):
        snaps = [snap("a"), snap("b")]
        items = [sess(f"id{i}", "a" if i % 2 else "b", ts=i, title=f"T{i}") for i in range(10)]
        items.append(sess("", "a", ts=99))                      # its conversation is gone
        out = studio_quick.recent_sessions_view(items, snaps)
        self.assertEqual([x["cli"] for x in out], ["id9", "id8", "id7", "id6", "id5", "id4"])
        self.assertEqual(out[0]["account"], "A")
        self.assertEqual(out[0]["color"], "#336699")

    def test_reset_timeline_only_used_windows_in_the_next_day(self):
        snaps = [snap("a", 40, 70, reset5=iso_in(2), reset7=iso_in(30)),     # 7d is beyond 24 h
                 snap("b", 0, 10, reset5=iso_in(1), reset7=iso_in(12)),      # 5h unused
                 snap("c", 50, signed_in=False, reset5=iso_in(3))]           # signed out
        with mock.patch("usage.time.time", return_value=NOW):
            out = studio_quick.reset_timeline(snaps, now=NOW)
        self.assertEqual([(r["key"], r["label"]) for r in out], [("a", "5h"), ("b", "7d")])
        self.assertAlmostEqual(out[0]["pos"], 2 / 24, places=2)
        self.assertIn("A", out[0]["tip"])

    def test_dots_far_enough_apart_get_a_name(self):
        snaps = [snap("a", 40, reset5=iso_in(2)), snap("b", 40, reset5=iso_in(2.5)), snap("c", 40, reset5=iso_in(12))]
        out = studio_quick.reset_timeline(snaps, now=NOW)
        self.assertEqual([r["named"] for r in out], [True, False, True])   # b sits on top of a
        self.assertTrue(out[0]["short"].endswith("5h"))

    def test_summary_says_how_many_are_ready_and_the_next_renewal(self):
        snaps = [snap("a", 10, 50, reset5=iso_in(3)), snap("b", 99, 100, reset5=iso_in(0.5)), snap("c", 20, 20)]
        with mock.patch.object(studio_quick.studio_widgets, "humanize_reset_ar", side_effect=lambda iso: f"<{iso}>"):
            text = studio_quick.today_summary(snaps, now=NOW)
            full = studio_quick.today_summary([snap("b", 99, 100, reset5=iso_in(1))], now=NOW)
        self.assertIn("2", text)                         # a and c are under 80%
        self.assertIn(f"<{iso_in(0.5)}>", text)          # b renews first
        self.assertIn(f"<{iso_in(1)}>", full)
        self.assertNotEqual(text.split("<")[0], full.split("<")[0])   # "no account ready" reads differently
        self.assertEqual(studio_quick.today_summary([snap("x", signed_in=False)]), "")


class DropSessionTest(unittest.TestCase):
    def _win(self):
        win = SimpleNamespace(_snapshots=[snap("a", 10), snap("b", 20)], bridge=mock.Mock(),
                              _ensure_unlocked=lambda: True, _offer_autopilot=mock.Mock())
        return win

    def test_drop_on_another_account_offers_the_move(self):
        win = self._win()
        with mock.patch.object(studio_core, "list_code_sessions", return_value=[sess("c1", "a", 1)]), \
                mock.patch.object(studio_core, "relay_target_ready", return_value=True):
            studio_quick.StudioQuickWindow._on_drop_session(win, "c1", "b")
        args, kwargs = win._offer_autopilot.call_args
        self.assertEqual(args[1].key, "b")
        self.assertEqual(kwargs, {"countdown": False, "stopped": False})

    def test_drop_on_its_own_account_or_an_unready_one_moves_nothing(self):
        win = self._win()
        with mock.patch.object(studio_core, "list_code_sessions", return_value=[sess("c1", "a", 1)]), \
                mock.patch.object(studio_core, "relay_target_ready", return_value=False):
            studio_quick.StudioQuickWindow._on_drop_session(win, "c1", "a")
            studio_quick.StudioQuickWindow._on_drop_session(win, "c1", "b")
        win._offer_autopilot.assert_not_called()
        self.assertEqual(win.bridge.set.call_count, 2)
        self.assertEqual([c.args[0] for c in win.bridge.cardNote.emit.call_args_list], ["a", "b"])   # on the card


class BeforeTheLimitTest(unittest.TestCase):
    def _win(self):
        return SimpleNamespace(_toast=None, _autopilot_busy=False, _offer_autopilot=mock.Mock())

    def test_offers_to_move_the_answering_session(self):
        win, snaps = self._win(), [snap("a", 85), snap("b", 10)]
        runs = {"idle": [studio_core.SessionRun("a", False)], "busy": [studio_core.SessionRun("a", True)],
                "other": [studio_core.SessionRun("b", True)]}
        with mock.patch.object(studio_features, "autopilot_mode", return_value="ask"), \
                mock.patch.object(studio_core, "running_sessions", return_value=runs), \
                mock.patch.object(studio_core, "list_code_sessions",
                                  return_value=[sess("idle", "a", 1), sess("busy", "a", 2)]), \
                mock.patch.object(studio_features, "choose_relay_target", return_value=snaps[1]):
            self.assertTrue(studio_ui.StudioWindow._offer_before_limit(win, snaps[0], snaps))
        args, kwargs = win._offer_autopilot.call_args
        self.assertEqual(args[0].cli_session_id, "busy")
        self.assertFalse(kwargs["stopped"])

    def test_quiet_when_autopilot_is_off_or_nothing_runs_there(self):
        win, snaps = self._win(), [snap("a", 85), snap("b", 10)]
        with mock.patch.object(studio_features, "autopilot_mode", return_value="off"):
            self.assertFalse(studio_ui.StudioWindow._offer_before_limit(win, snaps[0], snaps))
        with mock.patch.object(studio_features, "autopilot_mode", return_value="ask"), \
                mock.patch.object(studio_core, "running_sessions", return_value={}):
            self.assertFalse(studio_ui.StudioWindow._offer_before_limit(win, snaps[0], snaps))
        win._offer_autopilot.assert_not_called()


class RenewalReminderTest(unittest.TestCase):
    def test_a_stopped_session_is_offered_back_when_its_account_renews(self):
        win = SimpleNamespace(_quota_primed=True, _full_keys={"a"}, _alerted=set(),
                              _waiting={"a": ("cli-1", "Checkout page")}, _notify=mock.Mock(),
                              _account_notice_icon=lambda key: "")
        studio_ui.StudioWindow._announce_renewals(win, [snap("a", 5, 30)])
        title, body, click, _icon = win._notify.call_args[0]
        self.assertIn("Checkout page", body)
        self.assertEqual(click, ("session", "a", "cli-1"))
        self.assertEqual(win._waiting, {})


class UseFirstOrderTest(unittest.TestCase):
    """The cards from the screenshot of 2026-12-08, plus a fresh and a signed-out account."""

    def _snaps(self):
        return [
            snap("fjord", 100, 59, main=True, reset5=iso_in(2.95), reset7=iso_in(126.8)),   # full, back in 3 h
            snap("sawtooth", 23, 86, reset5=iso_in(4.6), reset7=iso_in(96.8)),                # room, but the week is going
            snap("mainline", 100, 83, reset5=iso_in(0.1), reset7=iso_in(109.8)),             # full, back in minutes
            snap("meridian", 14, 37, reset5=iso_in(3.0), reset7=iso_in(50)),                 # room that renews in 3 h
            snap("fresh", 0, 10, reset7=iso_in(120)),                                       # 5 h not started
            snap("nova", 40, 20, reset5=iso_in(1.0), reset7=iso_in(60)),                   # room that renews in 1 h
            snap("out", signed_in=False),
        ]

    def test_room_that_renews_soon_first_full_last(self):
        order = [s.key for s in studio_features.use_first_order(self._snaps(), now=NOW)]
        self.assertEqual(order, ["nova", "meridian", "fresh", "sawtooth", "mainline", "fjord", "out"])

    def test_the_real_order_is_left_alone(self):
        snaps = self._snaps()
        keys = [s.key for s in snaps]
        studio_features.use_first_order(snaps, now=NOW)
        self.assertEqual([s.key for s in snaps], keys)          # Ctrl+Alt+1…9 follow this one

    def test_cards_hold_still_while_a_session_is_dragged(self):
        win = SimpleNamespace(_snapshots=self._snaps(), _dragging=False)
        with mock.patch.object(studio_core, "get_studio_pref", return_value=True):
            first = [s.key for s in studio_quick.StudioQuickWindow._card_order(win)]
            win._dragging = True
            win._snapshots = list(reversed(win._snapshots))       # new data arrives mid-drag
            held = [s.key for s in studio_quick.StudioQuickWindow._card_order(win)]
        self.assertEqual(held, first)

    def test_switched_off_keeps_the_usual_order(self):
        win = SimpleNamespace(_snapshots=self._snaps(), _dragging=False)
        with mock.patch.object(studio_core, "get_studio_pref", return_value=False):
            got = [s.key for s in studio_quick.StudioQuickWindow._card_order(win)]
        self.assertEqual(got, [s.key for s in self._snaps()])


class SmartOrderTest(unittest.TestCase):
    """Quota about to be lost comes first, weighed by how much of it is left."""

    @staticmethod
    def _ending(key, seven, days, *, five=10, renews=False):
        s = snap(key, five, seven, reset5=iso_in(3), reset7=iso_in(150))
        s.sub_ends, s.sub_renews = NOW + days * 86400, renews
        return s

    def _order(self, snaps):
        return [s.key for s in studio_features.use_first_order(snaps, now=NOW)]

    def test_a_plan_about_to_stop_with_much_left_goes_first(self):
        snaps = [snap("plain", 30, 20, reset5=iso_in(1), reset7=iso_in(100)),
                 self._ending("trial", 15, days=2)]
        self.assertEqual(self._order(snaps), ["trial", "plain"])

    def test_a_plan_about_to_stop_with_1_percent_left_gets_no_priority(self):
        snaps = [snap("plain", 30, 20, reset5=iso_in(1), reset7=iso_in(100)),
                 self._ending("empty", 99, days=1)]
        self.assertEqual(self._order(snaps), ["plain", "empty"])
        self.assertEqual(studio_features.loss_risk(snaps[1], NOW)[0], 2)

    def test_more_left_and_a_closer_end_weigh_more(self):
        snaps = [self._ending("far_little", 80, days=6), self._ending("near_much", 10, days=1),
                 self._ending("near_little", 70, days=1)]
        self.assertEqual(self._order(snaps), ["near_much", "near_little", "far_little"])

    def test_a_plan_that_renews_is_not_about_to_be_lost(self):
        snaps = [snap("plain", 30, 20, reset5=iso_in(1), reset7=iso_in(100)),
                 self._ending("renews", 10, days=1, renews=True)]
        self.assertEqual(self._order(snaps), ["plain", "renews"])

    def test_a_week_that_renews_soon_with_much_unused_comes_next(self):
        snaps = [snap("plain", 30, 20, reset5=iso_in(1), reset7=iso_in(100)),
                 snap("week", 5, 30, reset5=iso_in(4), reset7=iso_in(10)),
                 self._ending("trial", 40, days=3)]
        self.assertEqual(self._order(snaps), ["trial", "week", "plain"])

    def test_a_full_5_hours_waits_even_when_the_plan_ends(self):
        snaps = [snap("plain", 30, 20, reset5=iso_in(1), reset7=iso_in(100)),
                 self._ending("blocked", 20, days=1, five=100)]
        self.assertEqual(self._order(snaps), ["plain", "blocked"])

    def test_the_card_says_why_it_is_on_top(self):
        self.assertIn("80", studio_features.priority_reason(self._ending("t", 20, days=2), NOW))
        self.assertEqual(studio_features.priority_reason(self._ending("e", 99, days=2), NOW), "")


class PaletteTest(unittest.TestCase):
    def test_matching_is_any_order_and_case(self):
        cmd = command_palette.Command("Open Work", lambda: None, hint="34% 5h")
        self.assertTrue(command_palette.matches(cmd, "work OPEN"))
        self.assertTrue(command_palette.matches(cmd, "5h"))
        self.assertFalse(command_palette.matches(cmd, "home"))

    def test_commands_cover_accounts_actions_and_recent_sessions(self):
        win = mock.Mock()
        win._snapshots = [snap("work", 34, 10), snap("home", 5, 5)]
        win.bridge._sessions = [{"cli": "c9", "title": "Fix login", "account": "Work", "color": "#fff"}]
        cmds = command_palette.build_commands(win)
        texts = [c.text for c in cmds]
        self.assertTrue(any("Work" in t for t in texts))
        self.assertTrue(any("Fix login" in t for t in texts))
        next(c for c in cmds if "Fix login" in c.text).run()
        win._on_open_relay.assert_called_with(session_cli="c9")
        cmds[0].run()
        win._on_focus_or_launch.assert_called_with("work")

    def test_palette_filters_and_runs_the_highlighted_command(self):
        ran = []
        cmds = [command_palette.Command("Alpha", lambda: ran.append("a")),
                command_palette.Command("Beta", lambda: ran.append("b"))]
        dlg = command_palette.CommandPalette(cmds)
        dlg.query.setText("bet")
        self.assertEqual(dlg.list.count(), 1)
        dlg._run_current()
        self.assertIs(dlg.chosen, cmds[1])


class ParallelPlanTest(unittest.TestCase):
    def test_tasks_go_round_robin_over_accounts_with_room_emptiest_first(self):
        snaps = [snap("full", 97), snap("mid", 50), snap("empty", 5), snap("out", 1, signed_in=False)]
        plan = cladx.plan_parallel(snaps, ["t1", "t2", "t3"])
        self.assertEqual([(t, s.key) for t, s in plan], [("t1", "empty"), ("t2", "mid"), ("t3", "empty")])

    def test_no_room_means_no_plan(self):
        self.assertEqual(cladx.plan_parallel([snap("full", 99)], ["t"]), [])

    def test_dry_run_prints_the_plan_and_starts_nothing(self):
        snaps = [snap("a", 10), snap("b", 50)]
        with mock.patch.object(cladx, "_accounts", return_value=snaps), \
                mock.patch("subprocess.Popen") as popen, \
                mock.patch("builtins.print") as out:
            cladx.cmd_parallel(SimpleNamespace(task=["one", "two"], file=None, accounts=None, cwd=None,
                                               claude_args="", timeout=0, dry_run=True, json=False))
        popen.assert_not_called()
        printed = " ".join(str(c.args[0]) for c in out.call_args_list)
        self.assertIn("A: one", printed)
        self.assertIn("B: two", printed)


if __name__ == "__main__":
    unittest.main()
