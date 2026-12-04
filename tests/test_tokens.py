"""Token usage per account, read from Claude Code transcripts (token_usage.py)."""
from __future__ import annotations

import sys
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import token_usage as tu


def _answer(mid: str, day: str, inp=10, out=5, cw=100, cr=1000) -> str:
    return json.dumps({"type": "assistant", "timestamp": f"{day}T12:00:00Z",
                       "message": {"id": mid, "usage": {"input_tokens": inp, "output_tokens": out,
                                                         "cache_creation_input_tokens": cw,
                                                         "cache_read_input_tokens": cr}}}) + "\n"


class ReadFileTests(unittest.TestCase):
    def test_one_answer_split_over_records_counts_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            p.write_text(_answer("m1", "2026-12-01") + _answer("m1", "2026-12-01") + _answer("m2", "2026-12-02")
                         + json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n", encoding="utf-8")
            entry = tu.read_file(p)
            t = tu.totals(entry["days"])
            self.assertEqual(t["answers"], 2)
            self.assertEqual(t["output"], 10)
            self.assertEqual(t["total"], 2 * (10 + 5 + 100 + 1000))

    def test_grown_file_is_read_from_where_it_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            p.write_text(_answer("m1", "2026-12-01"), encoding="utf-8")
            first = tu.read_file(p)
            with p.open("a", encoding="utf-8") as f:
                f.write(_answer("m2", "2026-12-01", out=7))
                f.write('{"type": "assistant", "message": {"id": "m3", "usage"')     # half written
            second = tu.read_file(p, first)
            self.assertEqual(tu.totals(second["days"])["output"], 12)
            self.assertLess(second["offset"], p.stat().st_size)                       # the half line waits

    def test_unchanged_file_is_not_read_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            p.write_text(_answer("m1", "2026-12-01"), encoding="utf-8")
            entry = tu.read_file(p)
            with mock.patch.object(Path, "open", side_effect=AssertionError("read again")):
                self.assertIs(tu.read_file(p, entry), entry)


class CollectTests(unittest.TestCase):
    def test_sessions_and_their_helper_agents_count_for_their_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            proj = root / "C--Shop"
            (proj / "abc" / "subagents").mkdir(parents=True)
            (proj / "abc.jsonl").write_text(_answer("m1", "2026-12-04"), encoding="utf-8")
            (proj / "abc" / "subagents" / "agent-1.jsonl").write_text(_answer("m2", "2026-12-04"), encoding="utf-8")
            (proj / "zzz.jsonl").write_text(_answer("m3", "2026-12-04"), encoding="utf-8")      # terminal session
            sessions = [SimpleNamespace(cli_session_id="abc", source_key="PRO", source_name="PRO")]
            snaps = [SimpleNamespace(key="PRO", display_name="PRO"), SimpleNamespace(key="MAX", display_name="MAX")]
            with mock.patch.object(tu, "CACHE_FILE", Path(tmp) / "cache.json"):
                report = tu.collect(root=root, sessions=sessions, snapshots=snaps)
                again = tu.collect(root=root, sessions=sessions, snapshots=snaps)
            s = tu.summary(report, "all")
            by = {r["key"]: r for r in s["accounts"]}
            self.assertEqual(by["PRO"]["answers"], 2)
            self.assertEqual(by["MAX"]["total"], 0)
            self.assertEqual(s["other"]["answers"], 1)
            self.assertEqual(s["all"]["answers"], 2)                    # terminal stays out of the total
            self.assertEqual(tu.summary(again, "all")["all"], s["all"])

    def test_periods(self):
        days = {"2026-12-04": [1, 1, 1, 1, 1], "2026-11-30": [1, 1, 1, 1, 1], "2026-10-01": [1, 1, 1, 1, 1]}
        today = date(2026, 12, 4)
        self.assertEqual(tu.totals(days, tu.period_start("today", today))["answers"], 1)
        self.assertEqual(tu.totals(days, tu.period_start("7d", today))["answers"], 2)
        self.assertEqual(tu.totals(days, tu.period_start("all", today))["answers"], 3)

    def test_compact_numbers(self):
        self.assertEqual(tu.compact(21_815_927_242), "21.8B")
        self.assertEqual(tu.compact(757_439), "757K")
        self.assertEqual(tu.compact(0), "0")


if __name__ == "__main__":
    unittest.main()
