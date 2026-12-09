# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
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


def _answer(mid: str, day: str, inp=10, out=5, cw=100, cr=1000, model="claude-opus-5-5") -> str:
    return json.dumps({"type": "assistant", "timestamp": f"{day}T12:00:00Z",
                       "message": {"id": mid, "model": model, "usage": {"input_tokens": inp, "output_tokens": out,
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


class CountingRulesTests(unittest.TestCase):
    def test_last_record_of_a_streamed_answer_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            p.write_text(_answer("m1", "2026-12-01", out=3) + _answer("m1", "2026-12-01", out=40), encoding="utf-8")
            t = tu.totals(tu.read_file(p)["days"])
            self.assertEqual((t["answers"], t["output"]), (1, 40))

    def test_cost_weights_each_kind_by_its_price(self):
        # Opus 5.5: $4 in, $20 out, $5 cache write (1.25x), $0.20 cache read per million
        self.assertEqual(tu.answer_cost("claude-opus-5-5", 1_000_000, 0, 0, 0), 4_000_000)
        self.assertEqual(tu.answer_cost("claude-opus-5-5", 0, 1_000_000, 1_000_000, 1_000_000), 25_200_000)
        self.assertEqual(tu.price_of("claude-opus-5.5"), tu.PRICES["claude-opus-5-5"])     # dotted id
        self.assertEqual(tu.price_of("claude-sonnet-9"), tu.PRICES["claude-sonnet-5-5"])  # unknown: family
        self.assertIsNone(tu.price_of("<synthetic>"))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            p.write_text(_answer("m1", "2026-12-01", inp=0, out=1_000_000, cw=0, cr=0), encoding="utf-8")
            self.assertAlmostEqual(tu.totals(tu.read_file(p)["days"])["cost"], 20.0)
        self.assertEqual(tu.money(10234.7), "$10,235")
        self.assertEqual(tu.money(3.2), "$3.20")

    def test_answers_copied_into_a_fork_count_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects" / "D--p"
            root.mkdir(parents=True)
            (root / "orig.jsonl").write_text(_answer("m1", "2026-12-01") + _answer("m2", "2026-12-01"), encoding="utf-8")
            (root / "fork.jsonl").write_text(_answer("m1", "2026-12-01") + _answer("m2", "2026-12-01")
                                             + _answer("m3", "2026-12-02"), encoding="utf-8")
            sessions = [SimpleNamespace(cli_session_id="orig", source_key="PRO", source_name="PRO"),
                        SimpleNamespace(cli_session_id="fork", source_key="PRO", source_name="PRO")]
            with mock.patch.object(tu, "CACHE_FILE", Path(tmp) / "cache.json"),                     mock.patch.object(tu.studio_core, "load_studio_meta", return_value={}):
                report = tu.collect(root=root.parent, sessions=sessions, snapshots=[])
            self.assertEqual(tu.summary(report, "all")["all"]["answers"], 3)

    def test_session_in_several_accounts_belongs_to_where_it_started(self):
        orig = SimpleNamespace(cli_session_id="c1", source_key="PRO", filename="local_1.json",
                               file_path=Path("C:/p/PRO/local_1.json"))
        relayed = SimpleNamespace(cli_session_id="c1", source_key="MAX", filename="local_1.json",
                                  file_path=Path("C:/p/MAX/local_1.json"))
        shared = SimpleNamespace(cli_session_id="c1", source_key="ULTRA", filename="local_1.json",
                                 file_path=Path("C:/p/ULTRA/local_1.json"))
        meta = {"relay_log": [{"dest_file": str(relayed.file_path)}],
                "shared_sessions": {"given": {"ULTRA": ["local_1.json"]}}}
        with mock.patch.object(tu.studio_core, "load_studio_meta", return_value=meta):
            for order in ([relayed, shared, orig], [orig, relayed, shared], [shared, orig, relayed]):
                self.assertEqual(tu.owners(order), {"c1": "PRO"})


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
            with mock.patch.object(tu, "CACHE_FILE", Path(tmp) / "cache.json"),                     mock.patch.object(tu.studio_core, "load_studio_meta", return_value={}):
                report = tu.collect(root=root, sessions=sessions, snapshots=snaps)
                again = tu.collect(root=root, sessions=sessions, snapshots=snaps)
            s = tu.summary(report, "all")
            by = {r["key"]: r for r in s["accounts"]}
            self.assertEqual(by["PRO"]["answers"], 2)
            self.assertEqual(by["MAX"]["total"], 0)
            self.assertEqual(s["other"]["answers"], 1)
            self.assertEqual(s["all"]["answers"], 2)                    # terminal stays out of the total
            self.assertEqual(tu.summary(again, "all")["all"], s["all"])

    def test_a_deleted_account_keeps_its_tokens_under_its_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            proj = root / "C--Shop"
            proj.mkdir(parents=True)
            (proj / "old.jsonl").write_text(_answer("m1", "2026-12-01"), encoding="utf-8")   # the deleted account's
            (proj / "abc.jsonl").write_text(_answer("m2", "2026-12-04"), encoding="utf-8")
            sessions = [SimpleNamespace(cli_session_id="abc", source_key="PRO", source_name="PRO")]
            snaps = [SimpleNamespace(key="PRO", display_name="PRO")]
            meta = {"removed_accounts": {"Work": {"name": "Work", "sessions": ["old"]}}}
            with mock.patch.object(tu, "CACHE_FILE", Path(tmp) / "cache.json"),                     mock.patch.object(tu.studio_core, "load_studio_meta", return_value=meta):
                report = tu.collect(root=root, sessions=sessions, snapshots=snaps)
        s = tu.summary(report, "all")
        by = {r["key"]: r for r in s["accounts"]}
        gone = by[tu.REMOVED + "Work"]
        self.assertEqual((gone["name"], gone["removed"], gone["answers"]), ("Work", True, 1))
        self.assertFalse(by["PRO"]["removed"])
        self.assertEqual(s["other"]["answers"], 0)                  # not "terminal, no account"
        self.assertEqual(s["all"]["answers"], 2)                    # and still in the total
        today = tu.summary(report, "today", today=date(2026, 12, 4))
        self.assertNotIn(tu.REMOVED + "Work", [r["key"] for r in today["accounts"]])   # nothing that day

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
