# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""«Move the sessions that stopped on a limit»: which sessions, and which account each goes to."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import rescue  # noqa: E402
import studio_core  # noqa: E402

NOW = 1_800_000_000.0


def acct(key, used, *, main=False, signed=True):
    rows = [("5h", float(used), ""), ("7d", float(used) / 2, "")] if used is not None else []
    return SimpleNamespace(key=key, display_name=key, is_main=main, signed_in=signed, rows=rows)


def sess(cli, key, minutes_ago, cwd="D:/p"):
    return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="", org_uuid="",
                                        filename="f", file_path=Path("f"), cli_session_id=cli, title=cli,
                                        cwd=cwd, last_activity="", sort_ts=NOW - minutes_ago * 60)


class RescueTests(unittest.TestCase):
    def plan(self, snaps, sessions, *, stopped=(), bound=None):
        return rescue.plan(snaps, sessions, {}, now=NOW, stopped=lambda c: c in stopped,
                           bound=bound or (lambda cwd: ""), ready=lambda s: True)

    def test_stopped_and_just_used_in_a_full_account_are_picked_others_are_not(self):
        snaps = [acct("Full", 100), acct("Busy", 60), acct("Room", 10)]
        sessions = [sess("stopped", "Busy", 120), sess("recent-in-full", "Full", 20),
                    sess("old-in-full", "Full", 300), sess("fine", "Busy", 5), sess("stopped-long-ago", "Busy", 9 * 60)]
        items = self.plan(snaps, sessions, stopped={"stopped", "stopped-long-ago"})
        self.assertEqual(sorted((i.session.cli_session_id, i.reason) for i in items),
                         [("recent-in-full", "full"), ("stopped", "stopped")])
        self.assertTrue(all(i.target_key == "Room" or i.target_key == "Busy" for i in items))

    def test_never_to_a_full_account_main_or_its_own_account(self):
        snaps = [acct("Full", 100), acct("Main", 0, main=True), acct("Other", 99), acct("Ok", 40)]
        items = self.plan(snaps, [sess("a", "Full", 10)])
        self.assertEqual([i.target_key for i in items], ["Ok"])

    def test_several_sessions_spread_over_the_accounts_with_room(self):
        snaps = [acct("Full", 100), acct("A", 10), acct("B", 20)]
        items = self.plan(snaps, [sess(f"s{n}", "Full", n) for n in range(1, 5)])
        targets = [i.target_key for i in items]
        self.assertEqual(sorted(set(targets)), ["A", "B"])          # not all four on the roomiest one

    def test_a_bound_project_goes_to_its_account_when_that_has_room(self):
        snaps = [acct("Full", 100), acct("Roomy", 0), acct("Home", 50)]
        items = self.plan(snaps, [sess("a", "Full", 10, cwd="D:/shop")],
                          bound=lambda cwd: "Home" if cwd == "D:/shop" else "")
        self.assertEqual(items[0].target_key, "Home")

    def test_nowhere_to_go_moves_nothing(self):
        self.assertEqual(self.plan([acct("Full", 100), acct("Also", 97)], [sess("a", "Full", 10)]), [])

    def test_one_conversation_listed_twice_is_moved_once(self):
        snaps = [acct("Full", 100), acct("Full2", 100), acct("Ok", 10)]
        items = self.plan(snaps, [sess("same", "Full", 10), sess("same", "Full2", 12)])
        self.assertEqual(len(items), 1)


if __name__ == "__main__":
    unittest.main()
