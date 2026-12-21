# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the autopilot, project binding, work modes, setup sync, search, backup, PIN,
forecast and the `cladx` command (studio_features.py, usage_history.py, cladx.py)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import engine
import studio_core
import studio_features as feats
import usage_history


def snap(key: str, five: float | None = None, seven: float | None = None, *, main: bool = False,
         signed_in: bool = True, running: bool = False, plan: str = "") -> studio_core.AccountSnapshot:
    rows = []
    if five is not None:
        rows.append(("5h", five, ""))
    if seven is not None:
        rows.append(("7d", seven, ""))
    return studio_core.AccountSnapshot(key=key, display_name=key, is_main=main, profile_dir=None,
                                       userdata_dir=None, color_hex="#C2410C", running=running,
                                       signed_in=signed_in, rows=rows, plan=plan)


class _MetaCase(unittest.TestCase):
    """Each test gets its own empty data folder."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for p in (mock.patch.object(engine, "RUNTIME_DIR", self.root / "data"),
                  mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "data" / "studio_meta.json"),
                  mock.patch.object(usage_history, "HISTORY_FILE", self.root / "data" / "usage_history.json")):
            p.start()
            self.addCleanup(p.stop)
        (self.root / "data").mkdir()


class AutopilotTargetTests(_MetaCase):
    def test_best_other_ready_account_that_is_not_almost_full(self):
        snaps = [snap("Main", 99, 50, main=True), snap("PRO", 10, 20), snap("MAX", 95, 10),
                 snap("TEAM", 5, 5, signed_in=False)]
        target = feats.choose_relay_target(snaps, "Main", ready=lambda s: True)
        self.assertEqual(target.key, "PRO")               # MAX is over the ceiling, TEAM signed out

    def test_project_binding_wins_and_unready_accounts_are_skipped(self):
        snaps = [snap("Main", 99, 50, main=True), snap("PRO", 10, 20), snap("ULTRA", 40, 40)]
        project = str(self.root / "shop")
        feats.bind_project(project, "ULTRA")
        sub = os.path.join(project, "api")
        self.assertEqual(feats.project_account(sub), "ULTRA")          # folders below count too
        self.assertEqual(feats.choose_relay_target(snaps, "Main", sub, ready=lambda s: True).key, "ULTRA")
        only_pro = feats.choose_relay_target(snaps, "Main", sub, ready=lambda s: s.key == "PRO")
        self.assertEqual(only_pro.key, "PRO")
        self.assertIsNone(feats.choose_relay_target(snaps, "Main", ready=lambda s: False))
        feats.unbind_project(project)
        self.assertEqual(feats.project_account(sub), "")

    def test_latest_session_skips_archived(self):
        class S:
            def __init__(self, ts, archived=False):
                self.sort_ts, self.is_archived = ts, archived
        old, new, archived = S(1), S(5), S(9, True)
        self.assertIs(feats.latest_session([old, archived, new]), new)
        self.assertIsNone(feats.latest_session([]))


class WorkModeTests(_MetaCase):
    def test_save_launch_delete(self):
        name = feats.save_work_mode("  Client   work ", ["MAX", "TEAM", "MAX"])
        self.assertEqual(name, "Client work")
        self.assertEqual(feats.work_modes()[name], ["MAX", "TEAM"])
        opened = []
        self.assertEqual(feats.launch_work_mode(name, {"MAX"}, opened.append), ["MAX"])   # TEAM was deleted
        self.assertEqual(opened, ["MAX"])
        feats.delete_work_mode(name)
        self.assertEqual(feats.work_modes(), {})
        with self.assertRaises(ValueError):
            feats.save_work_mode("x", [])


class SetupSyncTests(unittest.TestCase):
    def test_add_only_with_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp, "src"), Path(tmp, "dst")
            (src / "Claude Extensions" / "ext.a").mkdir(parents=True)
            (src / "Claude Extensions" / "ext.a" / "manifest.json").write_text("{}", encoding="utf-8")
            dst.mkdir()
            (src / "claude_desktop_config.json").write_text(json.dumps(
                {"mcpServers": {"github": {"command": "gh"}, "files": {"command": "new"}}}), encoding="utf-8")
            (src / "extensions-installations.json").write_text(json.dumps({"extensions": {"ext.a": {"v": 1}}}),
                                                                encoding="utf-8")
            (dst / "claude_desktop_config.json").write_text(json.dumps(
                {"mcpServers": {"files": {"command": "mine"}}, "other": 1}), encoding="utf-8")
            added = feats.sync_desktop_setup(src, dst)
            self.assertEqual(added, {"mcp": ["github"], "extensions": ["ext.a"]})
            cfg = json.loads((dst / "claude_desktop_config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["mcpServers"]["files"], {"command": "mine"})     # target's own copy kept
            self.assertEqual(cfg["other"], 1)
            self.assertTrue((dst / "claude_desktop_config.json.cladx-bak").is_file())
            self.assertTrue((dst / "Claude Extensions" / "ext.a" / "manifest.json").is_file())
            self.assertEqual(feats.sync_desktop_setup(src, dst), {"mcp": [], "extensions": []})   # idempotent
            self.assertEqual(feats.desktop_setup(dst)["mcp"], ["files", "github"])


class SearchTests(unittest.TestCase):
    def test_finds_text_across_chunk_borders(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "t.jsonl")
            path.write_bytes(b"x" * (feats._CHUNK - 3) + "Checkout Page bug".encode() + b"\n")
            self.assertIn("Checkout Page", feats.search_file(path, "checkout page"))
            self.assertEqual(feats.search_file(path, "absent"), "")
            self.assertEqual(feats.search_file(Path(tmp, "missing"), "x"), "")

    def test_title_project_and_account_match_without_reading_files(self):
        class S:
            title, cwd, source_name, cli_session_id = "Fix login", "D:/shop", "PRO", ""
        with mock.patch.object(studio_core, "find_cli_jsonl_path") as find:
            self.assertEqual(len(feats.search_sessions([S()], "shop")), 1)
            self.assertEqual(feats.search_sessions([S()], "zzz"), [])
            find.assert_not_called()


class BackupAndPinTests(_MetaCase):
    def test_backup_never_carries_the_pin(self):
        feats.save_work_mode("Work", ["MAX"])
        studio_core.set_studio_pref("autopilot", "auto")
        feats.set_pin("2468")
        studio_core.set_studio_pref("warmup_last", {"slot": "2026-12-04 05:00", "slots": ["2026-12-04 05:00"]})
        out = self.root / "backup.json"
        self.assertGreaterEqual(feats.export_settings(out), 2)
        text = out.read_text(encoding="utf-8")
        self.assertNotIn('"pin"', text)
        self.assertNotIn("hash", text)
        self.assertNotIn("warmup_last", text)              # this PC's run record stays on this PC
        feats.delete_work_mode("Work")
        feats.import_settings(out)
        self.assertEqual(feats.work_modes(), {"Work": ["MAX"]})
        self.assertTrue(feats.check_pin("2468"))          # the PIN in place survives an import
        bad = self.root / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            feats.import_settings(bad)

    def test_pin_is_hashed_and_checked(self):
        self.assertFalse(feats.pin_enabled())
        self.assertTrue(feats.check_pin("anything"))      # no PIN set: nothing to unlock
        for bad in ("123", "123456789", "12a4"):
            self.assertFalse(feats.valid_pin(bad))
            with self.assertRaises(ValueError):
                feats.set_pin(bad)
        feats.set_pin("135790")
        self.assertTrue(feats.pin_enabled())
        self.assertNotIn("135790", studio_core.STUDIO_META_FILE.read_text(encoding="utf-8"))
        self.assertTrue(feats.check_pin("135790"))
        self.assertFalse(feats.check_pin("135791"))
        feats.clear_pin()
        self.assertFalse(feats.pin_enabled())


class ForecastTests(unittest.TestCase):
    def test_pace_forecast_and_last_reading(self):
        now = time.time()
        data: dict = {}
        for day in range(4, 0, -1):                       # 10% of the week per day lately
            usage_history.update(data, "PRO", [("5h", 30.0, ""), ("7d", 60.0 - day * 10, "")], now - day * 86400)
        usage_history.update(data, "PRO", [("5h", 30.0, ""), ("7d", 60.0, "")], now)
        reset = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 6 * 86400))
        fc = usage_history.forecast(data, "PRO", [("7d", 60.0, reset)], now)
        self.assertGreater(fc["pace"], 0)
        self.assertFalse(fc["lasts"])                     # 40% left at ~10%/day runs out before 6 days
        self.assertEqual(usage_history.last_reading(data, "PRO", now), [("5h", 30.0, ""), ("7d", 60.0, "")])
        self.assertEqual(usage_history.last_reading(data, "PRO", now + 7 * 3600), [])     # too old
        self.assertEqual(usage_history.last_reading(data, "nobody", now), [])

    def test_week_id_is_iso(self):
        self.assertRegex(usage_history.week_id(time.time()), r"^\d{4}-W\d{2}$")


class PlanTests(unittest.TestCase):
    def test_plan_labels(self):
        P = studio_core.plan_from_profile
        self.assertEqual(P({"organization": {"organization_type": "claude_max", "rate_limit_tier": "default_claude_max_20x"}}), "Ultra")
        self.assertEqual(P({"organization": {"organization_type": "claude_ultra"}}), "Ultra")
        self.assertEqual(P({"organization": {"organization_type": "claude_max", "rate_limit_tier": "default_claude_max_5x"}}), "Max 5x")
        self.assertEqual(P({"organization": {"organization_type": "claude_team"}}), "Team")
        self.assertEqual(P({"account": {"has_claude_pro": True}}), "Pro")
        self.assertEqual(P(None), "")


class CliTests(unittest.TestCase):
    def test_statusline_and_json_hold_no_private_data(self):
        import cladx

        snaps = [snap("Main", 80, 40, main=True), snap("PRO", 10, 5, running=True, plan="Pro"), snap("MAX")]
        with mock.patch.object(studio_core, "pick_best_account", return_value=snaps[1]):
            self.assertEqual(cladx.statusline_text(snaps), "PRO 5h 10% · 7d 5%")
        with mock.patch.object(studio_core, "pick_best_account", return_value=snaps[1]):
            line = cladx.statusline_text([snaps[0], snaps[1].__class__(**{**snaps[1].__dict__, "running": False})])
        self.assertEqual(line, "Main 5h 80% · 7d 40% | best: PRO")
        self.assertEqual(cladx.statusline_text([]), "Cladx: no accounts")
        d = cladx.account_dict(snaps[1], 2, "PRO")
        self.assertEqual((d["plan"], d["left_pct"], d["best"]), ("Pro", 90.0, True))
        self.assertEqual(set(d), {"n", "key", "name", "main", "plan", "note", "open", "signed_in", "usage",
                                  "left_pct", "best", "inactive"})
        self.assertIsNone(cladx.account_dict(snaps[2], 3)["left_pct"])


class LaunchCommandTests(unittest.TestCase):
    def test_source_and_built_app(self):
        target, args, _ = studio_core.studio_launch()
        self.assertTrue(args.endswith('studio.pyw"'))
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", r"C:\Apps\Cladx\CladxSwitcher.exe"):
            target, args, workdir = studio_core.studio_launch()
            self.assertTrue(target.endswith("CladxSwitcher.exe"))
            self.assertEqual(args, "")
            self.assertTrue(studio_core.studio_command_line("--tray").endswith('CladxSwitcher.exe" --tray'))


class MotionFxTests(unittest.TestCase):
    """Widget motion: instant when motion is off, delayed close when on, never loses the result."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _dialog(self):
        from PySide6.QtWidgets import QDialog

        import motion_fx

        class D(motion_fx.FxDialog, QDialog):
            pass

        return D()

    def test_close_is_instant_when_motion_is_off(self):
        import motion_fx

        with mock.patch.object(motion_fx, "on", return_value=False):
            d = self._dialog()
            d.show()
            d.done(1)
            self.assertFalse(d.isVisible())
            self.assertEqual(d.result(), 1)

    def test_close_waits_for_the_fade_and_keeps_the_first_result(self):
        from PySide6.QtCore import QElapsedTimer

        import motion_fx

        with mock.patch.object(motion_fx, "on", return_value=True):
            d = self._dialog()
            d.show()
            d.done(1)
            d.done(0)                                  # a second click while leaving is ignored
            self.assertTrue(d.isVisible())
            clock = QElapsedTimer()
            clock.start()
            while d.isVisible() and clock.elapsed() < 3000:
                self.app.processEvents()
            self.assertFalse(d.isVisible())
            self.assertEqual(d.result(), 1)
            self.assertEqual(d.windowOpacity(), 1.0)     # ready to open again

    def test_rows_are_revealed_one_after_another(self):
        from PySide6.QtWidgets import QTableWidget

        import motion_fx

        table = QTableWidget(4, 1)
        with mock.patch.object(motion_fx, "on", return_value=True):
            motion_fx.reveal_rows(table, step_ms=1)
        self.assertFalse(table.isRowHidden(0))
        self.assertTrue(table.isRowHidden(3))
        with mock.patch.object(motion_fx, "on", return_value=False):
            other = QTableWidget(4, 1)
            motion_fx.reveal_rows(other)
            self.assertFalse(other.isRowHidden(3))

    def test_page_dots_jump_when_motion_is_off(self):
        import motion_fx

        with mock.patch.object(motion_fx, "on", return_value=False):
            dots = motion_fx.PageDots(3)
            dots.set_current(2)
            self.assertEqual(dots.current(), 2)
            dots.set_current(9)
            self.assertEqual(dots.current(), 2)


class RestartAsyncTests(unittest.TestCase):
    """Restarting a running account after a move must not block the UI thread (it froze the
    studio for up to ~20 s and Windows then closed it as "Not Responding")."""

    def test_runs_off_thread_and_ignores_a_second_click(self):
        import threading
        gate, seen, errors = threading.Event(), [], []

        def slow_restart(key, between=None):
            seen.append((key, threading.current_thread() is threading.main_thread()))
            gate.wait(5)

        with mock.patch.object(studio_core, "restart_account", slow_restart):
            t0 = time.monotonic()
            self.assertTrue(studio_core.restart_account_async("acc_1", errors.append))
            self.assertLess(time.monotonic() - t0, 0.5)
            self.assertFalse(studio_core.restart_account_async("acc_1", errors.append))
            gate.set()
            for _ in range(50):
                if "acc_1" not in studio_core._restarting:
                    break
                time.sleep(0.05)
        self.assertEqual(seen, [("acc_1", False)])
        self.assertEqual(errors, [])
        self.assertNotIn("acc_1", studio_core._restarting)

    def test_errors_are_reported_not_raised(self):
        errors = []
        with mock.patch.object(studio_core, "restart_account", side_effect=RuntimeError("boom")):
            studio_core.restart_account_async("acc_2", errors.append)
            for _ in range(50):
                if errors:
                    break
                time.sleep(0.05)
        self.assertEqual(errors, ["boom"])

    def test_main_account_is_protected(self):
        with self.assertRaises(ValueError):
            studio_core.restart_account_async(studio_core.MAIN_KEY)

    def test_the_between_step_is_passed_on_and_then_runs_after(self):
        step, got = (lambda: None), []
        with mock.patch.object(studio_core, "restart_account", lambda key, between=None: got.append(between)):
            studio_core.restart_account_async("acc_3", between=step, then=lambda: got.append("then"))
            for _ in range(50):
                if len(got) == 2:
                    break
                time.sleep(0.05)
        self.assertEqual(got, [step, "then"])


if __name__ == "__main__":
    unittest.main()
