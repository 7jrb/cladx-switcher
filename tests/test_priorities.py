# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""What a newly added account gets at once (its plan date, its place in the 5-hour cycle), the
plan countdown on the compact card, and recent activity grouped by project folder."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import studio_core  # noqa: E402
import studio_features  # noqa: E402
import warmup  # noqa: E402


class _Meta(unittest.TestCase):
    """Each test gets its own studio_meta.json."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        p = mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "data" / "studio_meta.json")
        p.start()
        self.addCleanup(p.stop)
        (self.root / "data").mkdir()

    def snap(self, key, **kw):
        folder = self.root / key
        folder.mkdir(exist_ok=True)
        base = dict(key=key, display_name=key, is_main=False, profile_dir=None, userdata_dir=folder,
                    color_hex="#336699", signed_in=True)
        base.update(kw)
        return studio_core.AccountSnapshot(**base)


class NewAccountPlanDateTests(_Meta):
    def test_a_new_account_with_its_claude_open_is_looked_at_again_within_minutes(self):
        now = time.time()
        locked = {"tried": now - 120, "error": "locked"}
        self.assertTrue(studio_core._subscription_due(locked, now))
        self.assertFalse(studio_core._subscription_due({"tried": now - 30, "error": "locked"}, now))

    def test_a_known_date_still_waits_its_hours(self):
        now = time.time()
        known = {"at": now - 3600, "ends": now + 30 * 86400, "tried": now - 120, "error": "locked"}
        self.assertFalse(studio_core._subscription_due(known, now))
        self.assertFalse(studio_core._subscription_due({"tried": now - 3600, "error": "HTTP 403"}, now))

    def test_the_fast_poll_asks_only_for_accounts_that_have_no_date(self):
        now = time.time()
        studio_core._mutate_studio_meta(lambda m: m.update(subs={
            "Old": {"status": "active", "ends": now + 9 * 86400, "renews": True, "at": now - 13 * 3600}}))
        asked: list = []
        fetch = lambda d: (asked.append(d.name), ({"status": "trialing", "ends": now + 3 * 86400, "renews": False}, ""))[1]
        snaps = [self.snap("Old"), self.snap("New")]
        self.assertEqual(studio_core.refresh_subscriptions(snaps, now=now, fetch=fetch, missing_only=True), 1)
        self.assertEqual(asked, ["New"])
        new = snaps[1]
        self.assertGreater(new.sub_ends, now)
        self.assertFalse(new.sub_renews)

    def test_while_its_window_is_open_the_card_says_when_the_date_comes(self):
        import studio_quick

        fetch = lambda _d: (None, "locked")
        snaps = [self.snap("New")]
        studio_core.refresh_subscriptions(snaps, fetch=fetch, missing_only=True)
        self.assertEqual(snaps[0].sub_wait, "locked")
        text, warn = studio_quick.subscription_status(snaps[0])
        self.assertTrue(text)
        self.assertFalse(warn)


class CountdownTests(unittest.TestCase):
    def _snap(self, days, *, renews=False, status="active"):
        s = studio_core.AccountSnapshot(key="a", display_name="a", is_main=False, profile_dir=None,
                                        userdata_dir=None, color_hex="#336699", signed_in=True)
        s.sub_ends, s.sub_renews, s.sub_status = (time.time() + days * 86400 if days is not None else 0.0), renews, status
        return s

    def test_days_left_and_a_warning_only_when_the_plan_stops_soon(self):
        import studio_quick

        big, _cap, warn = studio_quick.subscription_countdown(self._snap(3))
        self.assertEqual((big, warn), ("3", True))
        big, _cap, warn = studio_quick.subscription_countdown(self._snap(20))
        self.assertEqual((big, warn), ("20", False))
        big, _cap, warn = studio_quick.subscription_countdown(self._snap(3, renews=True))
        self.assertEqual((big, warn), ("3", False))                 # it renews: nothing is lost
        self.assertEqual(studio_quick.subscription_countdown(self._snap(None))[0], "—")

    def test_an_ended_plan_says_so(self):
        import studio_quick

        big, _cap, warn = studio_quick.subscription_countdown(self._snap(-2))
        self.assertTrue(warn)
        self.assertNotEqual(big, "-2")


    def test_the_card_is_painted_again_as_the_hours_run_down(self):
        import studio_ui

        now = 1_797_000_000.0
        with mock.patch.object(studio_ui.time, "time", return_value=now), \
                mock.patch.object(studio_ui.studio_core, "days_until", return_value=0):
            tick = [studio_ui._plan_tick(now + s) for s in (5 * 3600 + 60, 5 * 3600 + 30, 4 * 3600, 1800, 1700, -5)]
        left = [t[2] for t in tick]
        self.assertEqual(left[0], left[1])                          # not on every look
        self.assertEqual(len(set(left)), 5)
        self.assertEqual(studio_ui._plan_tick(0.0), ())


class NewAccountWarmupTests(_Meta):
    def test_a_new_account_joins_a_picked_list(self):
        studio_core.set_studio_pref("warmup", {"enabled": True, "mode": "auto", "accounts": ["Work"]})
        self.assertTrue(studio_core.join_warmup("New"))
        self.assertEqual(studio_core.get_studio_pref("warmup")["accounts"], ["Work", "New"])

    def test_all_accounts_already_covers_it(self):
        studio_core.set_studio_pref("warmup", {"enabled": True, "mode": "auto", "accounts": ["*"]})
        self.assertFalse(studio_core.join_warmup("New"))
        self.assertEqual(studio_core.get_studio_pref("warmup")["accounts"], ["*"])

    def test_a_name_used_before_starts_with_no_old_hold(self):
        studio_core.set_studio_pref("warmup_auto", {"New": {"next_try": "2099-01-01T00:00:00", "code": "denied"}})
        studio_core.join_warmup("New")
        self.assertNotIn("New", studio_core.get_studio_pref("warmup_auto"))

    def test_once_its_claude_code_copy_is_there_it_goes_on_the_next_minute(self):
        now = datetime(2026, 12, 11, 12, 0)
        tried = now - timedelta(minutes=3)
        state = {"tried": tried.isoformat(timespec="seconds"), "code": warmup.NO_CLI,
                 "next_try": (tried + warmup.AUTO_RETRY_SIGNIN).isoformat(timespec="seconds")}
        snap = self.snap("New")
        with mock.patch.object(warmup, "_token_state", return_value=("tok", "")), \
                mock.patch.object(warmup, "find_claude_cli", return_value=None):
            self.assertGreater(warmup.auto_next(snap, state, now), now)      # still no copy: it waits
        with mock.patch.object(warmup, "_token_state", return_value=("tok", "")), \
                mock.patch.object(warmup, "find_claude_cli", return_value="C:/claude.exe"):
            self.assertLessEqual(warmup.auto_next(snap, state, now), now)    # there now: due


class FolderActivityTests(unittest.TestCase):
    @staticmethod
    def _sess(cli, key, ts, cwd, title="t"):
        return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="", org_uuid="",
                                            filename="f", file_path=Path("f"), cli_session_id=cli, title=title,
                                            cwd=cwd, last_activity="", sort_ts=ts)

    def test_each_folder_once_with_its_last_session_newest_folder_first(self):
        sessions = [self._sess("a", "Work", 10, r"C:\code\shop", "old shop"),
                    self._sess("b", "Dev", 30, r"C:\code\shop", "new shop"),
                    self._sess("c", "Work", 20, r"C:\code\site", "site"),
                    self._sess("d", "Work", 40, r"C:\Users\me\scratch-2026-12-09-ab12", "chat"),
                    self._sess("e", "Work", 50, "", "no folder")]
        out = studio_features.recent_by_folder(sessions, {})
        self.assertEqual([name for name, _p, _i in out], ["shop", "site"])     # scratch and no folder left out
        self.assertEqual(out[0][2][0][0].title, "new shop")
        self.assertEqual(len(out[0][2]), 2)

    def test_one_conversation_in_two_accounts_counts_once_where_it_runs(self):
        run = studio_core.SessionRun("Dev", True)
        sessions = [self._sess("x", "Work", 50, r"C:\code\shop"), self._sess("x", "Dev", 40, r"C:\code\shop")]
        out = studio_features.recent_by_folder(sessions, {"x": [run]})
        items = out[0][2]
        self.assertEqual(len(items), 1)
        self.assertEqual((items[0][0].source_key, items[0][1]), ("Dev", "busy"))

    def test_the_same_folder_written_two_ways_is_one_folder(self):
        sessions = [self._sess("a", "Work", 10, r"C:\Code\Shop"), self._sess("b", "Work", 20, "c:/code/shop/")]
        self.assertEqual(len(studio_features.recent_by_folder(sessions, {})), 1)


if __name__ == "__main__":
    unittest.main()
