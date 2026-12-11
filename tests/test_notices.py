# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Notifications on time and about the right thing: reset times that do not jitter, a renewal told
when it happens, a click that never runs another notice's action, and the studio's own notice when
a Code session finishes."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import limit_watch  # noqa: E402
import session_done  # noqa: E402
import studio_core  # noqa: E402
import usage  # noqa: E402


class ResetTimeTests(unittest.TestCase):
    def test_the_same_reset_read_twice_is_the_same_time(self):
        a = usage.reset_minute("2026-12-09T18:49:59.813509+00:00")
        b = usage.reset_minute("2026-12-09T18:50:00.067861+00:00")
        self.assertEqual(a, b)
        self.assertEqual(a, "2026-12-09T18:50:00+00:00")

    def test_other_zones_and_bad_values(self):
        self.assertEqual(usage.reset_minute("2026-12-09T21:50:10+03:00"), "2026-12-09T18:50:00+00:00")
        self.assertEqual(usage.reset_minute("2026-12-09T18:50:40Z"), "2026-12-09T18:51:00+00:00")
        self.assertEqual(usage.reset_minute(""), "")
        self.assertEqual(usage.reset_minute(None), "")
        self.assertEqual(usage.reset_minute("soon"), "soon")

    def test_a_window_past_its_reset_has_renewed(self):
        now = time.time()
        past = usage.reset_minute(time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 120)))
        future = usage.reset_minute(time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now + 3600)))
        rows = [("5h", 100.0, past), ("7d", 41.0, future), ("Fable", 7.0, "")]
        self.assertEqual(usage.renewed_rows(rows, now), [("5h", 0.0, past), ("7d", 41.0, future), ("Fable", 7.0, "")])

    def test_auto_warm_up_still_sees_when_the_renewed_window_ended(self):
        import datetime as dt

        import warmup

        now = time.time()
        ended = usage.reset_minute(time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 30)))
        snap = SimpleNamespace(rows=usage.renewed_rows([("5h", 100.0, ended)], now))
        sent = (dt.datetime.now() - dt.timedelta(hours=4, minutes=50)).isoformat(timespec="seconds")
        end = warmup.window_end(snap, {"sent": sent})
        self.assertIsNotNone(end)
        self.assertLess(abs(end.timestamp() - dt.datetime.fromisoformat(ended).timestamp()), 1)


class RenewalNoticeTests(unittest.TestCase):
    def _window(self, full: set[str], waiting: dict | None = None):
        import studio_ui

        told = []
        win = SimpleNamespace(_quota_primed=True, _full_keys=set(full), _waiting=dict(waiting or {}),
                              _notify=lambda *a: told.append(a), _account_notice_icon=lambda key: "")
        return win, told, studio_ui.StudioWindow._announce_renewals

    def _snap(self, key: str, rows):
        return studio_core.AccountSnapshot(key=key, display_name=key.title(), is_main=False, profile_dir=None,
                                           userdata_dir=None, color_hex="#fff", signed_in=True, rows=rows)

    def test_told_once_when_the_full_window_renews(self):
        win, told, announce = self._window({"mee6"})
        snap = self._snap("mee6", [("5h", 0.0, ""), ("7d", 30.0, "2999-01-01T00:00:00+00:00")])
        announce(win, [snap])
        announce(win, [snap])
        self.assertEqual(len(told), 1)
        self.assertEqual(told[0][2], ("open", "mee6"))
        self.assertNotIn("mee6", win._full_keys)

    def test_still_full_on_the_other_window_says_nothing(self):
        win, told, announce = self._window({"mee6"})
        announce(win, [self._snap("mee6", [("5h", 0.0, ""), ("7d", 100.0, "2999-01-01T00:00:00+00:00")])])
        self.assertEqual(told, [])
        self.assertIn("mee6", win._full_keys)

    def test_a_stopped_session_is_offered_to_go_on(self):
        win, told, announce = self._window({"mee6"}, {"mee6": ("cli-1", "Fix login")})
        announce(win, [self._snap("mee6", [("5h", 0.0, "")])])
        self.assertEqual(told[0][2], ("session", "mee6", "cli-1"))

    def test_nothing_before_the_first_reading(self):
        win, told, announce = self._window({"mee6"})
        win._quota_primed = False
        announce(win, [self._snap("mee6", [("5h", 0.0, "")])])
        self.assertEqual(told, [])


class NoticeClickTests(unittest.TestCase):
    def _clear(self, ages: list[float], actions: list | None = None, **kw) -> bool:
        import studio_ui

        now = time.monotonic()
        actions = actions if actions is not None else [None] * len(ages)
        win = SimpleNamespace(_tray_shown=[(now - a, c) for a, c in zip(ages, actions)])
        return studio_ui.StudioWindow._click_is_clear(win, **kw)

    def test_the_only_notice_since_the_last_click_is_clear_even_hours_later(self):
        self.assertTrue(self._clear([4 * 3600]))

    def test_the_toast_on_screen_alone_is_the_one_clicked(self):
        self.assertTrue(self._clear([3600, 3]))

    def test_an_old_notice_in_the_list_never_runs_the_newest_action(self):
        self.assertFalse(self._clear([3000, 600]))          # 50 min old and 10 min old: which one?

    def test_two_toasts_side_by_side_are_not_clear(self):
        self.assertFalse(self._clear([4, 3]))

    def test_notices_that_all_ask_for_the_same_thing_are_clear(self):
        one = ("session", "mee6", "7f1c")                   # it waited for you, then it finished
        self.assertTrue(self._clear([4, 3], [one, one]))
        self.assertTrue(self._clear([3000, 600], [one, one]))

    def test_notices_about_different_sessions_are_not_clear(self):
        self.assertFalse(self._clear([4, 3], [("session", "mee6", "7f1c"), ("session", "work", "9a2b")]))
        self.assertFalse(self._clear([4, 3], [None, ("session", "mee6", "7f1c")]))

    def test_update_runs_only_from_its_own_toast_on_screen(self):
        self.assertTrue(self._clear([2], on_screen_only=True))
        self.assertFalse(self._clear([600], on_screen_only=True))      # alone, but in the list now
        self.assertFalse(self._clear([4, 3], on_screen_only=True))
        self.assertFalse(self._clear([3600, 2], on_screen_only=True))  # an older one is still unclicked

    def test_a_click_answers_only_its_own_notice(self):
        import studio_ui

        now = time.monotonic()
        acted = []
        win = SimpleNamespace(_tray_shown=[(now - 3600, ("open", "a")), (now - 2, ("open", "b"))],
                              _tray_click=("open", "b"),
                              _bring_studio_front=lambda: acted.append("front"),
                              _on_focus_or_launch=lambda k: acted.append(k))
        win._click_is_clear = lambda **kw: studio_ui.StudioWindow._click_is_clear(win, **kw)
        studio_ui.StudioWindow._on_tray_message_clicked(win)
        self.assertEqual(acted, ["b"])
        self.assertEqual(len(win._tray_shown), 1)                      # the hour-old one still counts
        win._tray_click = ("open", "c")
        studio_ui.StudioWindow._on_tray_message_clicked(win)            # a later click from the list
        self.assertEqual(acted, ["b", "c"])

    def test_a_click_on_a_notice_without_action_also_answers_it(self):
        import studio_ui

        now = time.monotonic()
        acted = []
        win = SimpleNamespace(_tray_shown=[(now - 7200, None)], _tray_click=None,
                              _bring_studio_front=lambda: acted.append("front"))
        win._click_is_clear = lambda **kw: studio_ui.StudioWindow._click_is_clear(win, **kw)
        studio_ui.StudioWindow._on_tray_message_clicked(win)          # the close-to-tray balloon, say
        self.assertEqual((acted, win._tray_shown), (["front"], []))

    def test_nothing_shown_is_not_clear(self):
        self.assertFalse(self._clear([]))


class SessionDoneTests(unittest.TestCase):
    def _w(self):
        return session_done.Watcher(min_busy=20, settle=2.5)

    def test_a_long_answer_that_ends_is_told_once_after_it_settles(self):
        w = self._w()
        self.assertEqual(w.step([("a", "mee6", "busy", "Fix login")], 0), [])
        self.assertEqual(w.step([("a", "mee6", "busy", "Fix login")], 30), [])
        self.assertEqual(w.step([("a", "mee6", "idle", "Fix login")], 45), [])         # not settled yet
        done = w.step([("a", "mee6", "idle", "Fix login")], 48)
        self.assertEqual([(d.kind, d.cli_session_id, d.key, d.name) for d in done],
                         [("done", "a", "mee6", "Fix login")])
        self.assertEqual(w.step([("a", "mee6", "idle", "Fix login")], 51), [])

    def test_waiting_for_a_permission_is_not_finished(self):
        w = self._w()
        w.step([("a", "mee6", "busy", "Fix login")], 0)
        told = w.step([("a", "mee6", "waiting", "Fix login")], 30)
        self.assertEqual([n.kind for n in told], ["waiting"])
        self.assertEqual(w.step([("a", "mee6", "waiting", "Fix login")], 60), [])      # told once
        w.step([("a", "mee6", "busy", "Fix login")], 90)                                # allowed: works on
        w.step([("a", "mee6", "idle", "Fix login")], 120)
        done = w.step([("a", "mee6", "idle", "Fix login")], 123)
        self.assertEqual([n.kind for n in done], ["done"])
        self.assertGreaterEqual(done[0].busy_seconds, 120)

    def test_an_answer_that_goes_on_by_itself_is_not_done_yet(self):
        w = self._w()
        w.step([("a", "mee6", "busy", "")], 0)
        w.step([("a", "mee6", "idle", "")], 30)
        self.assertEqual(w.step([("a", "mee6", "busy", "")], 31), [])
        self.assertEqual(w.step([("a", "mee6", "idle", "")], 60), [])
        self.assertEqual([n.kind for n in w.step([("a", "mee6", "idle", "")], 63)], ["done"])

    def test_a_quick_reply_is_no_news(self):
        w = self._w()
        w.step([("a", "mee6", "busy", "")], 0)
        w.step([("a", "mee6", "idle", "")], 5)
        self.assertEqual(w.step([("a", "mee6", "idle", "")], 9), [])

    def test_a_closed_or_crashed_session_is_not_finished(self):
        w = self._w()
        w.step([("a", "mee6", "busy", "")], 0)
        self.assertEqual(w.step([], 60), [])
        self.assertEqual(w.step([("a", "mee6", "idle", "")], 70), [])
        self.assertEqual(w.step([("a", "mee6", "idle", "")], 75), [])

    def test_one_conversation_open_in_two_accounts(self):
        w = self._w()
        two = lambda st: [("a", "old", "idle", "Fix"), ("a", "new", st, "Fix")]
        w.step(two("busy"), 0)
        told = w.step(two("waiting"), 30)
        self.assertEqual([(n.kind, n.key) for n in told], [("waiting", "new")])
        self.assertEqual(w.step(two("waiting"), 33), [])                  # not again every look
        self.assertEqual(w.step(two("waiting"), 36), [])
        w.step(two("busy"), 40)
        w.step(two("idle"), 60)
        done = w.step(two("idle"), 63)
        self.assertEqual([(n.kind, n.key) for n in done], [("done", "new")])   # the account that worked

    def test_a_stale_waiting_row_in_the_old_account_does_not_hide_the_new_one(self):
        w = self._w()
        w.step([("a", "old", "waiting", "Fix"), ("a", "new", "idle", "Fix")], 0)
        w.step([("a", "old", "waiting", "Fix"), ("a", "new", "busy", "Fix")], 10)
        w.step([("a", "old", "waiting", "Fix"), ("a", "new", "idle", "Fix")], 40)
        done = w.step([("a", "old", "waiting", "Fix"), ("a", "new", "idle", "Fix")], 43)
        self.assertEqual([(n.kind, n.key) for n in done], [("done", "new")])
        self.assertEqual(w.step([("a", "new", "idle", "Fix")], 50), [])            # old window closed: nothing

    def test_closing_the_working_process_mid_answer_is_not_finished(self):
        w = self._w()
        w.step([("a", "A", "busy", ""), ("a", "", "idle", "")], 0)
        self.assertEqual(w.step([("a", "", "idle", "")], 30), [])
        self.assertEqual(w.step([("a", "", "idle", "")], 40), [])

    def test_what_was_already_so_when_the_app_started_is_not_news(self):
        w = self._w()
        self.assertEqual(w.step([("a", "mee6", "waiting", ""), ("b", "mee6", "idle", "")], 0), [])
        self.assertEqual(w.step([("a", "mee6", "waiting", ""), ("b", "mee6", "idle", "")], 100), [])


class LimitStopTests(unittest.TestCase):
    def _transcript(self, root: Path, cli: str, last: dict) -> None:
        folder = root / "D--project"
        folder.mkdir(parents=True, exist_ok=True)
        lines = [{"type": "user", "message": {"content": "go"}}, last]
        (folder / f"{cli}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    def test_a_stop_on_the_limit_is_not_a_finished_answer(self):
        root = Path(tempfile.mkdtemp())
        self._transcript(root, "stopped", {"type": "assistant", "isApiErrorMessage": True, "error": "rate_limit",
                                           "message": {"model": "<synthetic>", "content": "limit"}})
        self._transcript(root, "done", {"type": "assistant", "message": {"model": "claude", "content": "All set."}})
        self.assertTrue(limit_watch.stopped_on_limit("stopped", root))
        self.assertFalse(limit_watch.stopped_on_limit("done", root))
        self.assertFalse(limit_watch.stopped_on_limit("missing", root))


class LiveStatesTests(unittest.TestCase):
    def test_registry_entries_of_running_processes_only(self):
        entries = [{"pid": 10, "sessionId": "a", "status": "busy", "name": "Fix login"},
                   {"pid": 11, "sessionId": "b", "status": "idle"},
                   {"pid": 99, "sessionId": "gone", "status": "busy"}]
        procs = [(10, 1, r"C:\acct\claude.exe", ""), (11, 1, r"C:\term\claude.exe", "")]
        with mock.patch.object(studio_core, "_registry", return_value=entries), \
             mock.patch.object(studio_core.winproc, "list_processes", return_value=procs), \
             mock.patch.object(studio_core, "_run_owner", side_effect=lambda exe: "mee6" if "acct" in exe else ""):
            self.assertEqual(studio_core.live_session_states(),
                             [("a", "mee6", "busy", "Fix login"), ("b", "", "idle", "")])



class ClickAndUpdateGuardTests(unittest.TestCase):
    def test_a_pulled_release_takes_its_button_away(self):
        import studio_ui

        set_update, prefs = mock.Mock(), {}
        win = SimpleNamespace(_update_release=object(), _update_busy=None, _set_update=set_update)
        with mock.patch.object(studio_core, "set_studio_pref", side_effect=prefs.__setitem__):
            studio_ui.StudioWindow._on_update_gone(win)
        set_update.assert_called_once_with(None)
        self.assertIsNone(prefs["update_release"])

    def test_never_while_it_is_downloading(self):
        import studio_ui

        win = SimpleNamespace(_update_release=object(), _update_busy=0.4, _set_update=mock.Mock())
        studio_ui.StudioWindow._on_update_gone(win)
        win._set_update.assert_not_called()

    def test_the_still_running_balloon_forgets_an_older_notice_action(self):
        src = (Path(__file__).resolve().parents[1] / "app" / "studio_ui.py").read_text(encoding="utf-8")
        at = src.index("self._tray_notified_once = True")
        self.assertIn("self._tray_click = None", src[at:at + 300])


class RenewedEverywhereTests(unittest.TestCase):
    def test_every_caller_gets_renewed_windows(self):
        now = time.time()
        past = usage.reset_minute(time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 120)))
        snap = studio_core.AccountSnapshot(key="b", display_name="B", is_main=False, profile_dir=None,
                                           userdata_dir=None, color_hex="#fff", signed_in=True,
                                           rows=[("5h", 100.0, past)])
        with mock.patch.object(studio_core, "_list_account_snapshots", return_value=[snap]):
            got = studio_core.list_account_snapshots(fetch_usage=True)
        self.assertEqual(got[0].rows, [("5h", 0.0, past)])
        self.assertIs(studio_core.pick_best_account(got), snap)

    def test_forecast_does_not_promise_a_renewal_that_already_happened(self):
        import usage_history

        now = time.time()
        past = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 60))
        with mock.patch.object(usage_history, "pace_per_day", return_value=30.0):
            fc = usage_history.forecast({}, "b", [("7d", 0.0, past)], now)
        self.assertFalse(fc["lasts"])

    def test_a_slow_pace_after_a_renewed_week_lasts(self):
        import usage_history

        now = time.time()
        past = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 60))
        with mock.patch.object(usage_history, "pace_per_day", return_value=5.0):
            fc = usage_history.forecast({}, "b", [("7d", 0.0, past)], now)
        self.assertTrue(fc["lasts"])                                   # 20 days of quota, 7-day week
        self.assertEqual(fc["reset"], 0.0)


if __name__ == "__main__":
    unittest.main()
