# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""«Tidy sessions» (archive the duplicates, the dead, the never-started and the old of each project;
one undo) and the history menu as the owner sets it up (pinned and hidden folders, order, sizes)."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tests"))

import studio_core  # noqa: E402
import studio_features  # noqa: E402
import test_move_all  # noqa: E402
import tidy_sessions  # noqa: E402

cli = test_move_all.cli
DAY = 86400.0
NOW = 1_800_000_000.0


class TidyTests(test_move_all.MoveAllTests):
    """Uses the move tests' two accounts: Work (src_dir) and Dev (dst_dir)."""

    def setUp(self) -> None:
        super().setUp()
        self.alive: set = set()

    def entry(self, n: int, key: str = "Work", *, days: float = 0.0, cwd: str = r"D:\p", size: int = 900_000,
              **extra):
        folder = self.src_dir if key == "Work" else self.dst_dir
        path = folder / f"local_{n}_{key}.json"
        at = int((NOW - days * DAY) * 1000)
        path.write_text(json.dumps({"sessionId": f"local_{n}", "cliSessionId": cli(n), "title": f"T{n}",
                                    "cwd": cwd, "lastFocusedAt": at, **extra}), encoding="utf-8")
        self.alive.add(cli(n))
        return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="a", org_uuid="o",
                                            filename=path.name, file_path=path, cli_session_id=cli(n),
                                            title=f"T{n}", cwd=cwd, last_activity="", sort_ts=NOW - days * DAY,
                                            raw_bytes=size)

    def plan(self, sessions, runs=None, keep=5):
        return tidy_sessions.plan(sessions, runs or {}, now=NOW, keep=keep,
                                  exists=lambda s: s.cli_session_id in self.alive)

    def test_each_kind_of_clutter_and_why(self):
        recent = [self.entry(i, days=0.1) for i in range(1, 6)]               # the newest five of D:\p
        old = self.entry(6, days=4)                                           # sixth, idle: older
        twin_old = self.entry(7, "Work", days=3)
        twin_new = self.entry(7, "Dev", days=0.5, cwd=r"D:\other")            # used last here: stays
        gone = self.entry(8, days=0.2, cwd=r"D:\x")
        self.alive.discard(cli(8))
        empty = self.entry(9, days=3, size=4_000, cwd=r"D:\y")
        fresh_empty = self.entry(10, days=0.1, size=4_000, cwd=r"D:\z")       # just started: stays
        items = {i.session.file_path.name: i for i in self.plan(recent + [old, twin_old, twin_new, gone, empty, fresh_empty])}
        self.assertEqual({k: i.reason for k, i in items.items()},
                         {old.file_path.name: "older", twin_old.file_path.name: "duplicate",
                          gone.file_path.name: "missing", empty.file_path.name: "empty"})
        self.assertEqual(items[twin_old.file_path.name].kept_in, "Dev")

    def test_a_session_that_went_on_under_another_id_is_not_missing(self):
        went_on = self.entry(1, days=0.1, lastAssistantCliSessionId="later-id", priorCliSessionIds=["old-id"])
        gone = self.entry(2, days=0.1, priorCliSessionIds=["old-id-2"])
        on_disk = {"later-id"}
        with mock.patch.object(studio_core, "find_cli_jsonl_path",
                               side_effect=lambda c, cwd: "x" if c in on_disk else None):
            self.assertTrue(tidy_sessions._conversation_on_disk(went_on))
            self.assertFalse(tidy_sessions._conversation_on_disk(gone))
            items = tidy_sessions.plan([went_on, gone], {}, now=NOW, keep=5)
        self.assertEqual([(i.session.title, i.reason) for i in items], [("T2", "missing")])

    def test_starred_answering_and_main_are_never_touched(self):
        starred = self.entry(1, days=9, size=10, isStarred=True)
        busy = self.entry(2, days=9, size=10)
        main = self.entry(3, days=9, size=10)
        main.source_key = studio_core.MAIN_KEY
        runs = {cli(2): [studio_core.SessionRun("Work", True)]}
        self.assertEqual(self.plan([starred, busy, main], runs), [])

    def test_how_many_a_project_keeps_is_the_owners_choice(self):
        sessions = [self.entry(i, days=3 + i) for i in range(1, 8)]
        self.assertEqual(len(self.plan(sessions, keep=5)), 2)
        self.assertEqual(len(self.plan(sessions, keep=3)), 4)
        self.assertEqual([i.session.title for i in self.plan(sessions, keep=3)], ["T4", "T5", "T6", "T7"])

    def test_archive_then_undo_puts_every_one_back(self):
        sessions = [self.entry(i, days=3 + i) for i in range(1, 8)]
        res = tidy_sessions.run(self.plan(sessions, keep=5))
        self.assertEqual((res["archived"], res["by_account"], res["later"]), (2, {"Work": 2}, []))
        archived = [s for s in sessions if json.loads(s.file_path.read_text()).get("isArchived")]
        self.assertEqual(len(archived), 2)
        self.assertEqual(tidy_sessions.last_batch(), res["batch"])
        with mock.patch.object(studio_core, "list_code_sessions", return_value=sessions):
            back = tidy_sessions.undo(res["batch"])
        self.assertEqual(back["restored"], 2)
        self.assertFalse(any(json.loads(s.file_path.read_text()).get("isArchived") for s in sessions))
        self.assertEqual(tidy_sessions.last_batch(), "")

    def test_an_open_idle_window_restarts_once_and_a_busy_one_shows_it_later(self):
        sessions = [self.entry(i, days=3 + i) for i in range(1, 8)]
        self.plans["Work"] = "restart"
        tidy_sessions.run(self.plan(sessions, keep=5))
        self.assertEqual(self.restarted, ["Work"])
        self.plans["Work"] = "later"
        more = [self.entry(i, days=20 + i) for i in range(20, 23)]
        res = tidy_sessions.run(self.plan(sessions + more, keep=5))
        self.assertEqual(res["later"], ["Work"])

    def test_picked_sessions_archive_with_the_same_undo_but_main_and_starred_stay(self):
        a, starred = self.entry(1), self.entry(2, isStarred=True)
        main = self.entry(3)
        main.source_key = studio_core.MAIN_KEY
        res = tidy_sessions.archive([a, starred, main])
        self.assertEqual(res["archived"], 1)
        self.assertTrue(json.loads(a.file_path.read_text())["isArchived"])
        self.assertNotIn("isArchived", json.loads(main.file_path.read_text()))


for _name in dir(test_move_all.MoveAllTests):          # those run in test_move_all
    if _name.startswith("test_"):
        setattr(TidyTests, _name, None)


class HistoryMenuTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(studio_core, "STUDIO_META_FILE", Path(tmp.name) / "meta.json")
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def sess(c, ts, cwd, key="Work"):
        return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="", org_uuid="",
                                            filename="f", file_path=Path("f"), cli_session_id=c, title=c,
                                            cwd=cwd, last_activity="", sort_ts=ts)

    def folders(self, loose=False):
        sessions = [self.sess("a", 50, r"C:\code\alpha"), self.sess("b", 40, r"C:\code\beta"),
                    self.sess("c", 30, r"C:\code\gamma"), self.sess("d", 20, r"C:\code\delta"),
                    self.sess("e", 60, "")]
        return studio_features.recent_by_folder(sessions, {}, None, include_loose=loose)

    def names(self, folders):
        return [f[0] for f in folders]

    def test_every_folder_when_asked_and_loose_sessions_as_one_group(self):
        self.assertEqual(self.names(self.folders()), ["alpha", "beta", "gamma", "delta"])
        loose = self.folders(loose=True)
        self.assertEqual(self.names(loose), ["", "alpha", "beta", "gamma", "delta"])
        self.assertEqual(loose[0][1], "")

    def test_pinned_first_hidden_apart_then_by_use_or_by_name_within_the_count(self):
        folders = self.folders()
        self.assertTrue(studio_features.toggle_folder("pinned", r"C:\code\delta"))
        self.assertTrue(studio_features.toggle_folder("hidden", r"C:\Code\Beta\\"))   # however it is written
        shown, hidden = studio_features.arrange_folders(folders)
        self.assertEqual((self.names(shown), self.names(hidden)), (["delta", "alpha", "gamma"], ["beta"]))
        studio_features.set_history_pref("sort", "name")
        studio_features.set_history_pref("folders", 1)
        shown, _ = studio_features.arrange_folders(folders)
        self.assertEqual(self.names(shown), ["delta", "alpha"])            # pinned ones on top of the count
        self.assertFalse(studio_features.toggle_folder("pinned", r"C:\code\delta"))
        self.assertFalse(studio_features.toggle_folder("hidden", r"C:\code\beta"))
        self.assertEqual(studio_features.history_prefs()["pinned"], [])

    def test_bad_saved_settings_fall_back_to_the_defaults(self):
        studio_core.set_studio_pref(studio_features.HISTORY_PREF,
                                    {"folders": -3, "sort": "weird", "pinned": "x", "loose": 1, "tidy_keep": 3})
        prefs = studio_features.history_prefs()
        self.assertEqual((prefs["folders"], prefs["sort"], prefs["pinned"], prefs["loose"], prefs["tidy_keep"]),
                         (8, "recent", [], True, 3))
        self.assertEqual(tidy_sessions.keep_per_project(), 3)


if __name__ == "__main__":
    unittest.main()
