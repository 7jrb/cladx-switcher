# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Every session of one account moved to another in one go, and claude.ai's passing Cloudflare
check no longer holds a new account's plan date back for hours."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import move_all  # noqa: E402
import studio_core  # noqa: E402
import usage  # noqa: E402


def cli(n: int) -> str:
    return f"{n:08d}-1111-2222-3333-444444444444"


class MoveAllTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src_dir = self.root / "Work" / "s"
        self.dst_dir = self.root / "Dev" / "s"
        self.src_dir.mkdir(parents=True)
        self.dst_dir.mkdir(parents=True)
        dirs = {"Work": [self.src_dir], "Dev": [self.dst_dir], studio_core.MAIN_KEY: []}
        self.plans = {"Work": "done", "Dev": "done"}
        self.restarted: list = []

        def restart(key, between):
            self.restarted.append(key)
            between()

        for p in (mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "meta.json"),
                  mock.patch.object(studio_core, "_account_session_dirs", side_effect=lambda k: dirs.get(k, [])),
                  mock.patch.object(studio_core, "_resolve_target_session_dir",
                                    side_effect=lambda s, k: ("a", "o", dirs[k][0])),
                  mock.patch.object(studio_core, "window_plan", side_effect=lambda k: self.plans.get(k, "done")),
                  mock.patch.object(studio_core, "restart_account", side_effect=restart),
                  mock.patch.object(studio_core, "focus_or_launch_account"),
                  mock.patch.object(studio_core, "front_again"),
                  mock.patch.object(studio_core, "find_cli_jsonl_path", return_value=None)):
            p.start()
            self.addCleanup(p.stop)

    def _session(self, n: int, *, model="claude-opus-5", effort="xhigh", key="Work"):
        path = (self.src_dir if key == "Work" else self.dst_dir) / f"local_{n}.json"
        path.write_text(json.dumps({"sessionId": f"local_{n}", "cliSessionId": cli(n), "title": f"T{n}",
                                    "model": model, "effort": effort, "cwd": "D:\\p"}), encoding="utf-8")
        return studio_core.CodeSessionEntry(source_key=key, source_name=key, account_uuid="a", org_uuid="o",
                                            filename=path.name, file_path=path, cli_session_id=cli(n),
                                            title=f"T{n}", cwd="D:\\p", last_activity="", sort_ts=float(n))

    def _dest(self, n: int) -> dict:
        return json.loads((self.dst_dir / f"local_{cli(n)}.json").read_text(encoding="utf-8"))

    def test_every_idle_session_moves_with_its_model_and_effort_and_the_old_ones_are_archived(self):
        sessions = [self._session(1), self._session(2, model="claude-opus-5-5", effort="high")]
        p = move_all.plan("Work", "Dev", sessions, runs={})
        res = move_all.run(p)
        self.assertEqual(sorted(res["moved"]), ["T1", "T2"])
        self.assertEqual((self._dest(1)["model"], self._dest(1)["effort"]), ("claude-opus-5", "xhigh"))
        self.assertEqual((self._dest(2)["model"], self._dest(2)["effort"]), ("claude-opus-5-5", "high"))
        self.assertTrue(all(json.loads(s.file_path.read_text())["isArchived"] for s in sessions))
        self.assertEqual((res["archived"], res["target_how"], self.restarted), ("done", "done", []))

    def test_a_session_answering_now_waits_for_its_turn(self):
        sessions = [self._session(1), self._session(2)]
        p = move_all.plan("Work", "Dev", sessions, runs={cli(2): [studio_core.SessionRun("Work", True)]})
        self.assertEqual(([s.title for s in p.movable], [s.title for s in p.busy]), (["T1"], ["T2"]))
        res = move_all.run(p)
        self.assertEqual((res["moved"], res["busy"]), (["T1"], ["T2"]))
        self.assertFalse((self.dst_dir / f"local_{cli(2)}.json").exists())

    def test_open_idle_windows_restart_once_each_around_their_writes(self):
        self.plans = {"Work": "restart", "Dev": "restart"}
        move_all.run(move_all.plan("Work", "Dev", [self._session(1), self._session(2)], runs={}))
        self.assertEqual(self.restarted, ["Dev", "Work"])               # one restart per side, not per session

    def test_a_target_with_an_answer_under_way_refuses_the_whole_move(self):
        self.plans["Dev"] = "later"
        with self.assertRaises(RuntimeError):
            move_all.run(move_all.plan("Work", "Dev", [self._session(1)], runs={}))
        self.assertFalse((self.dst_dir / f"local_{cli(1)}.json").exists())

    def test_nothing_moves_into_main_and_main_is_never_archived(self):
        self.assertTrue(move_all.check(move_all.plan("Work", studio_core.MAIN_KEY, [self._session(1)], runs={})))
        main_sess = self._session(3)
        main_sess.source_key = studio_core.MAIN_KEY
        res = move_all.run(move_all.plan(studio_core.MAIN_KEY, "Dev", [main_sess], runs={}))
        self.assertEqual(res["archived"], "main")
        self.assertFalse(json.loads(main_sess.file_path.read_text()).get("isArchived"))

    def test_a_target_that_never_opened_its_code_tab_is_refused_with_the_way_forward(self):
        with mock.patch.object(studio_core, "_account_session_dirs", return_value=[]):
            self.assertIn("Code", move_all.check(move_all.plan("Work", "Dev", [self._session(1)], runs={})))

    def test_one_deleted_there_by_the_owner_stays_deleted(self):
        (self.dst_dir / f"deleted_{cli(1)}.json").write_text("{}", encoding="utf-8")
        res = move_all.run(move_all.plan("Work", "Dev", [self._session(1), self._session(2)], runs={}))
        self.assertEqual((res["moved"], res["skipped_deleted"]), (["T2"], ["T1"]))

    def test_undo_puts_everything_back_and_keeps_entries_that_were_there_before(self):
        before = self.dst_dir / f"local_{cli(2)}.json"
        before.write_text(json.dumps({"sessionId": f"local_{cli(2)}", "cliSessionId": cli(2), "isArchived": True}),
                          encoding="utf-8")
        sessions = [self._session(1), self._session(2)]
        res = move_all.run(move_all.plan("Work", "Dev", sessions, runs={}))
        self.assertFalse(json.loads(before.read_text())["isArchived"])   # it goes on there: out of its archive
        self.assertEqual(len(move_all.batch_rows(res["batch"])), 2)
        move_all.undo_batch(res["batch"])
        self.assertFalse((self.dst_dir / f"local_{cli(1)}.json").exists())    # made by the move: removed
        self.assertTrue(before.exists())                                       # was there before: kept
        self.assertFalse(any(json.loads(s.file_path.read_text())["isArchived"] for s in sessions))
        self.assertEqual(move_all.batch_rows(res["batch"]), [])

    def test_each_moved_session_keeps_its_own_line_in_the_move_history(self):
        res = move_all.run(move_all.plan("Work", "Dev", [self._session(1)], runs={}))
        hist = studio_core.relay_history()
        self.assertEqual([(h["mode"], h["target_key"], h.get("batch")) for h in hist], [("resume", "Dev", res["batch"])])


class _Headers(dict):
    def get(self, k, d=None):
        return super().get(k.lower(), d)


def _challenge() -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://claude.ai/x", 403, "Forbidden", _Headers({"cf-mitigated": "challenge"}),
                                  io.BytesIO(b"<title>Just a moment...</title>"))


class CloudflareCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        p = mock.patch.object(usage, "_session_header", return_value=("sessionKey=x", "live"))
        p.start()
        self.addCleanup(p.stop)

    def test_a_check_that_passes_on_the_second_try_gives_the_date(self):
        answers = [_challenge(), [{"uuid": "o", "capabilities": ["chat"]}], {"status": "active", "next_charge_at": "2027-01-01T00:00:00Z"}]

        def api(url, header, timeout):
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a

        slept = []
        with mock.patch.object(usage, "_api_get", side_effect=api):
            parsed, err = usage.fetch_subscription(Path("."), sleep=slept.append)
        self.assertEqual((err, bool(parsed["ends"]), slept), ("", True, [usage.CHALLENGE_RETRY_SECONDS]))

    def test_a_check_twice_is_a_short_wait_not_a_refusal(self):
        with mock.patch.object(usage, "_api_get", side_effect=lambda *a: (_ for _ in ()).throw(_challenge())):
            self.assertEqual(usage.fetch_subscription(Path("."), sleep=lambda s: None), (None, usage.CHALLENGE))

    def test_a_real_refusal_is_still_one(self):
        err = urllib.error.HTTPError("u", 403, "Forbidden", _Headers({}), io.BytesIO(b'{"error":"permission"}'))
        with mock.patch.object(usage, "_api_get", side_effect=lambda *a: (_ for _ in ()).throw(err)):
            self.assertEqual(usage.fetch_subscription(Path("."), sleep=lambda s: None), (None, "HTTP 403"))

    def test_after_a_check_a_new_account_is_tried_again_in_minutes_then_less_often(self):
        now = time.time()
        first = {"tried": now - 11 * 60, "error": usage.CHALLENGE, "fails": 1}
        self.assertTrue(studio_core._subscription_due(first, now))                  # 10 minutes
        third = {"tried": now - 11 * 60, "error": usage.CHALLENGE, "fails": 3}
        self.assertFalse(studio_core._subscription_due(third, now))                 # 40 minutes by now
        self.assertTrue(studio_core._subscription_due(dict(third, tried=now - 41 * 60), now))
        self.assertFalse(studio_core._subscription_due({"tried": now - 3600, "error": "HTTP 403"}, now))   # still 3 h


if __name__ == "__main__":
    unittest.main()


class MoveAllMenuTests(unittest.TestCase):
    def test_the_menu_lists_the_other_ready_accounts_but_never_main(self):
        from types import SimpleNamespace
        from PySide6.QtWidgets import QApplication
        import glass
        import studio_ui

        QApplication.instance() or QApplication([])

        def snap(key, main=False):
            return studio_core.AccountSnapshot(key=key, display_name=key, is_main=main, profile_dir=None,
                                               userdata_dir=None, color_hex="#336699", signed_in=True,
                                               rows=[("5h", 10.0, ""), ("7d", 20.0, "")])

        snaps = [snap("Work"), snap("Dev"), snap("Lab"), snap(studio_core.MAIN_KEY, main=True)]
        fake = SimpleNamespace(_snapshots=snaps, _on_move_all=mock.Mock())
        fake._move_targets = lambda source: [s for s in snaps if s.key != source]
        menu = glass.GlassMenu()
        with mock.patch.object(studio_ui, "_account_icon", return_value=studio_ui.QIcon()):
            studio_ui.StudioWindow.add_move_all_menu(fake, menu, "Work")
        sub = menu.actions()[0].menu()
        labels = [a.text() for a in sub.actions()]
        self.assertEqual([lbl.split()[0] for lbl in labels], ["Dev", "Lab"])
        self.assertIn("5h 10%", labels[0])
        sub.actions()[1].trigger()
        fake._on_move_all.assert_called_once_with("Work", "Lab")
