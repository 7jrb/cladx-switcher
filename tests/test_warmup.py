"""Tests for the scheduled warm-up (warmup.py, `cladx warmup`, warmup_dialog.py).

Mocks only: no account is ever messaged, no scheduled task is created, and every test writes to
its own temporary data folder.
"""
from __future__ import annotations

import sys
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import engine
import studio_core
import warmup

FAKE_TOKEN = "sk-ant-oat01-" + "x" * 60


def snap(key: str, *, main: bool = False, userdata: Path | None = None) -> studio_core.AccountSnapshot:
    return studio_core.AccountSnapshot(key=key, display_name=key, is_main=main, profile_dir=userdata,
                                       userdata_dir=userdata, color_hex="#C2410C", signed_in=True)


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        self.ud = self.root / "ud"
        self.ud.mkdir()
        patches = [
            mock.patch.object(engine, "RUNTIME_DIR", self.root / "data"),
            mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "data" / "studio_meta.json"),
            mock.patch.object(warmup, "find_claude_cli", return_value=r"C:\fake\claude.exe"),
            mock.patch.object(studio_core, "_read_oauth_entry",
                              return_value={"token": FAKE_TOKEN, "expiresAt": 4_102_444_800_000}),
            # a real scheduled task or PowerShell must never run from a test
            mock.patch.object(subprocess, "run", side_effect=AssertionError("real subprocess in a test")),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.snaps = [snap("Main", main=True, userdata=self.ud), snap("PRO", userdata=self.ud),
                      snap("MAX", userdata=self.ud)]


def fake_cli(reply: str = "هلا", *, is_error: bool = False, code: int = 0, calls: list | None = None):
    def run(cmd, **kw):
        if calls is not None:
            calls.append((cmd, kw))
        out = json.dumps({"type": "result", "is_error": is_error, "result": reply})
        return subprocess.CompletedProcess(cmd, code, stdout=out, stderr="")
    return run


class SelectAccountsTests(_Case):
    def test_all_never_includes_the_main_account(self):
        self.assertEqual([s.key for s in warmup.select_accounts(self.snaps, ["all"])], ["PRO", "MAX"])
        self.assertEqual([s.key for s in warmup.select_accounts(self.snaps, [warmup.ALL])], ["PRO", "MAX"])

    def test_main_only_when_named_or_numbered(self):
        self.assertEqual([s.key for s in warmup.select_accounts(self.snaps, ["main"])], ["Main"])
        self.assertEqual([s.key for s in warmup.select_accounts(self.snaps, ["1", "3"])], ["Main", "MAX"])
        self.assertEqual([s.key for s in warmup.select_accounts(self.snaps, ["pro", "PRO"])], ["PRO"])

    def test_unknown_account_is_an_error(self):
        with self.assertRaises(ValueError):
            warmup.select_accounts(self.snaps, ["nobody"])


class WarmUpTests(_Case):
    def test_success_and_command_shape(self):
        calls: list = []
        results = warmup.warm_up(["PRO"], snaps=self.snaps, runner=fake_cli(calls=calls))
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].ok)
        self.assertEqual(results[0].code, warmup.OK)
        self.assertEqual(results[0].reply, "هلا")
        cmd, kw = calls[0]
        self.assertIn("-p", cmd)
        self.assertEqual(cmd[cmd.index("--model") + 1], "haiku")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertIn("--no-session-persistence", cmd)
        self.assertNotIn(FAKE_TOKEN, " ".join(cmd))             # never on the command line
        env = kw["env"]
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], FAKE_TOKEN)
        cfg = Path(env["CLAUDE_CONFIG_DIR"])
        self.assertTrue(str(cfg).startswith(str(self.root / "data")))
        self.assertNotIn("ANTHROPIC_API_KEY", env)

    def test_child_env_drops_api_keys_and_session_identity(self):
        base = {"ANTHROPIC_API_KEY": "k", "CLAUDE_CODE_ENTRYPOINT": "x", "CLAUDECODE": "1", "PATH": "p"}
        env = warmup.child_env("tok", self.root, base)
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("CLAUDE_CODE_ENTRYPOINT", env)
        self.assertNotIn("CLAUDECODE", env)
        self.assertEqual(env["PATH"], "p")
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "tok")

    def test_results_are_recorded_without_secrets(self):
        warmup.warm_up(["PRO"], snaps=self.snaps,
                       runner=fake_cli(f"Invalid token {FAKE_TOKEN}", is_error=True, code=1))
        raw = (self.root / "data" / "studio_meta.json").read_text(encoding="utf-8")
        self.assertNotIn(FAKE_TOKEN, raw)
        res = warmup.last_run()["results"]["PRO"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], warmup.EXPIRED)

    def test_signed_out_and_expired_accounts_are_not_run(self):
        with mock.patch.object(studio_core, "_read_oauth_entry", return_value=None):
            res = warmup.warm_up(["PRO"], snaps=self.snaps, runner=fake_cli(calls=(calls := [])))
        self.assertEqual(res[0].code, warmup.SIGNED_OUT)
        with mock.patch.object(studio_core, "_read_oauth_entry",
                               return_value={"token": FAKE_TOKEN, "expiresAt": 1000}):
            res = warmup.warm_up(["PRO"], snaps=self.snaps, runner=fake_cli(calls=calls))
        self.assertEqual(res[0].code, warmup.EXPIRED)
        self.assertEqual(calls, [])

    def test_timeout_and_one_retry(self):
        attempts = {"n": 0}

        def flaky(cmd, **kw):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise subprocess.TimeoutExpired(cmd, 1)
            return fake_cli()(cmd, **kw)

        slept: list = []
        res = warmup.warm_up(["PRO"], snaps=self.snaps, runner=flaky, retry_delay=5, sleep=slept.append)
        self.assertTrue(res[0].ok)
        self.assertEqual(slept, [5])
        self.assertEqual(attempts["n"], 2)

    def test_missing_cli(self):
        with mock.patch.object(warmup, "find_claude_cli", return_value=None):
            res = warmup.warm_up(["PRO"], snaps=self.snaps, runner=fake_cli())
        self.assertEqual(res[0].code, warmup.NO_CLI)


class CliLookupTests(unittest.TestCase):
    def test_npm_cmd_shim_resolves_to_the_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            npm = Path(tmp)
            (npm / "claude.cmd").write_text("@echo off")
            self.assertIsNone(warmup._real_exe(str(npm / "claude.cmd")))
            exe = npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"")
            self.assertEqual(warmup._real_exe(str(npm / "claude.cmd")), str(exe))


class ScheduleTests(_Case):
    def _settings(self, **kw):
        s = warmup.default_settings()
        s.update({"enabled": True, "time": "05:00", **kw})
        return s

    def test_parse_time_and_days(self):
        self.assertEqual(warmup.parse_time("5:07"), (5, 7))
        with self.assertRaises(ValueError):
            warmup.parse_time("25:00")
        self.assertEqual(warmup.parse_days("weekdays"), ["mon", "tue", "wed", "thu", "fri"])
        self.assertEqual(warmup.parse_days("fri, Monday"), ["mon", "fri"])
        with self.assertRaises(ValueError):
            warmup.parse_days("someday")

    def test_next_due(self):
        s = self._settings(days=["mon", "wed"])
        # Fri 2026-12-04 10:00 -> Mon 2026-12-07 05:00
        self.assertEqual(warmup.next_due(datetime(2026, 12, 4, 10, 0), s), datetime(2026, 12, 7, 5, 0))
        self.assertEqual(warmup.next_due(datetime(2026, 12, 7, 4, 59), s), datetime(2026, 12, 7, 5, 0))
        self.assertIsNone(warmup.next_due(datetime(2026, 12, 4), dict(s, enabled=False)))
        self.assertIsNone(warmup.next_due(datetime(2026, 12, 4), dict(s, days=[])))

    def test_slot_is_due_once_within_grace(self):
        warmup.save_settings(self._settings())
        self.assertEqual(warmup.current_slot(datetime(2026, 12, 4, 4, 59)), "")
        self.assertEqual(warmup.current_slot(datetime(2026, 12, 4, 6, 30)), "2026-12-04 05:00")
        self.assertEqual(warmup.current_slot(datetime(2026, 12, 4, 7, 30)), "")     # past the grace
        self.assertTrue(warmup.is_due(datetime(2026, 12, 4, 5, 1)))
        self.assertTrue(warmup.claim_slot("2026-12-04 05:00"))
        self.assertFalse(warmup.claim_slot("2026-12-04 05:00"))
        self.assertFalse(warmup.is_due(datetime(2026, 12, 4, 5, 1)))

    def test_run_if_due_runs_the_saved_accounts_once(self):
        warmup.save_settings(self._settings(accounts=[warmup.ALL]))
        calls: list = []
        kw = dict(snaps=self.snaps, runner=fake_cli(calls=calls), retry_delay=0)
        self.assertIsNone(warmup.run_if_due(datetime(2026, 12, 4, 4, 0), **kw))
        res = warmup.run_if_due(datetime(2026, 12, 4, 5, 2), **kw)
        self.assertEqual(sorted(r.key for r in res), ["MAX", "PRO"])          # main left out
        self.assertIsNone(warmup.run_if_due(datetime(2026, 12, 4, 5, 3), **kw))
        self.assertEqual(len(calls), 2)
        self.assertEqual(warmup.last_run()["slot"], "2026-12-04 05:00")

    def test_per_account_times_run_each_account_at_its_own_time(self):
        warmup.save_settings(self._settings(accounts=[warmup.ALL], per_account=True,
                                            times={"PRO": "05:00", "MAX": "06:00", studio_core.MAIN_KEY: "07:00"}))
        s = warmup.load_settings()
        self.assertEqual(warmup.schedule_times(s), ["05:00", "06:00"])        # Main is not in "all"
        self.assertEqual(warmup.time_for(s, "MAX"), "06:00")
        calls: list = []
        kw = dict(snaps=self.snaps, runner=fake_cli(calls=calls), retry_delay=0)
        self.assertEqual([r.key for r in warmup.run_if_due(datetime(2026, 12, 4, 5, 2), **kw)], ["PRO"])
        self.assertEqual([r.key for r in warmup.run_if_due(datetime(2026, 12, 4, 6, 1), **kw)], ["MAX"])
        self.assertIsNone(warmup.run_if_due(datetime(2026, 12, 4, 6, 2), **kw))
        self.assertEqual(len(calls), 2)
        self.assertEqual(warmup.next_due_for("MAX", datetime(2026, 12, 4, 6, 30), s), datetime(2026, 12, 5, 6, 0))
        xml = warmup.task_xml(s, now=datetime(2026, 12, 4))
        self.assertEqual(xml.count("<CalendarTrigger>"), 2)
        self.assertIn("<StartBoundary>2026-12-04T06:00:00</StartBoundary>", xml)

    def test_a_late_task_run_catches_up_the_night_once(self):
        warmup.save_settings(self._settings(accounts=["PRO", "MAX"], per_account=True,
                                            times={"PRO": "05:00", "MAX": "06:00"}))
        calls: list = []
        kw = dict(snaps=self.snaps, runner=fake_cli(calls=calls), retry_delay=0)
        res = warmup.run_scheduled(datetime(2026, 12, 4, 9, 30), **kw)          # the PC slept past both
        self.assertEqual(sorted(r.key for r in res), ["MAX", "PRO"])
        self.assertIsNone(warmup.run_scheduled(datetime(2026, 12, 4, 9, 31), **kw))

    def test_shared_time_and_helpers(self):
        s = warmup._clean_settings({"time": "05:00", "per_account": False, "times": {"PRO": "09:00", "x": "bad"},
                                    "clock": "12"})
        self.assertEqual(warmup.schedule_times(s), ["05:00"])
        self.assertEqual(warmup.time_for(s, "PRO"), "05:00")
        self.assertEqual(s["times"], {"PRO": "09:00"})
        self.assertEqual(s["clock"], "12")
        self.assertEqual(warmup.renews_at("23:00"), "04:00")
        self.assertEqual(warmup.spread_times("23:30", 3), ["23:30", "00:30", "01:30"])

    def test_a_removed_or_renamed_account_never_stops_the_others(self):
        warmup.save_settings(self._settings(accounts=["PRO", "GoneAfterRename"]))
        res = warmup.run_if_due(datetime(2026, 12, 4, 5, 2), snaps=self.snaps, runner=fake_cli(), retry_delay=0)
        self.assertEqual([r.key for r in res], ["PRO"])
        with self.assertRaises(ValueError):                      # typed by hand: still an error
            warmup.select_accounts(self.snaps, ["GoneAfterRename"])

    def test_rename_and_delete_keep_the_warmup_selection_in_step(self):
        warmup.save_settings(self._settings(accounts=["PRO", "MAX"], per_account=True,
                                            times={"PRO": "05:00", "MAX": "06:00"}))
        studio_core._rekey_account_links("PRO", "WORK")
        s = warmup.load_settings()
        self.assertEqual((s["accounts"], s["times"]), (["WORK", "MAX"], {"WORK": "05:00", "MAX": "06:00"}))
        studio_core._cleanup_profile_meta("MAX")
        s = warmup.load_settings()
        self.assertEqual((s["accounts"], s["times"]), (["WORK"], {"WORK": "05:00"}))

    def test_disabled_schedule_never_runs(self):
        warmup.save_settings(self._settings(enabled=False))
        self.assertIsNone(warmup.run_scheduled(datetime(2026, 12, 4, 5, 0), snaps=self.snaps,
                                               runner=fake_cli()))

    def test_task_xml(self):
        xml = warmup.task_xml(self._settings(days=["mon", "fri"], wake=True), now=datetime(2026, 12, 4))
        self.assertIn("<StartBoundary>2026-12-04T05:00:00</StartBoundary>", xml)
        self.assertIn("<Monday />", xml)
        self.assertIn("<Friday />", xml)
        self.assertNotIn("<Sunday />", xml)
        self.assertIn("<WakeToRun>true</WakeToRun>", xml)
        self.assertIn("warmup now --scheduled", xml)
        self.assertIn("<StartWhenAvailable>true</StartWhenAvailable>", xml)
        self.assertIn("<WakeToRun>false</WakeToRun>", warmup.task_xml(self._settings(wake=False)))
        with self.assertRaises(ValueError):
            warmup.task_xml(self._settings(days=[]))

    def test_create_remove_and_status_use_schtasks(self):
        calls: list = []

        def fake(cmd, **kw):
            calls.append(list(cmd))
            if cmd[0] == "powershell":
                out = json.dumps({"state": "Ready", "next": "2026-12-05T05:00:00", "last": "", "result": 267011,
                                  "wake": True})
                return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
            if "/XML" in cmd:
                xml_path = Path(cmd[cmd.index("/XML") + 1])
                self.assertIn("WakeToRun", xml_path.read_bytes().decode("utf-16"))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        warmup.apply_schedule(self._settings(), runner=fake)
        self.assertEqual(calls[0][:4], ["schtasks", "/Create", "/TN", warmup.TASK_NAME])
        self.assertTrue(warmup.load_settings()["enabled"])
        self.assertEqual(warmup.task_status(runner=fake)["state"], "Ready")
        self.assertTrue(warmup.remove_task(runner=fake))
        self.assertIn("/Delete", calls[-1])
        warmup.apply_schedule(self._settings(enabled=False), runner=fake)
        self.assertIn("/Delete", calls[-1])

    def test_failed_create_raises(self):
        def fake(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="ERROR: Access is denied.")

        with self.assertRaises(RuntimeError):
            warmup.create_task(self._settings(), runner=fake)

    def test_task_status_when_missing(self):
        def fake(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="not found")

        self.assertEqual(warmup.task_status(runner=fake), {"exists": False})

    def test_settings_are_cleaned(self):
        clean = warmup.save_settings({"enabled": 1, "time": "nonsense", "days": ["sun", "bogus", "mon"],
                                      "accounts": ["PRO", 3, ""], "message": "  hi  ", "model": "bad model!"})
        self.assertEqual(clean["time"], warmup.DEFAULT_TIME)
        self.assertEqual(clean["days"], ["mon", "sun"])
        self.assertEqual(clean["accounts"], ["PRO"])
        self.assertEqual(clean["message"], "hi")
        self.assertEqual(clean["model"], warmup.DEFAULT_MODEL)
        self.assertFalse(warmup.default_settings()["wake"])


class CladxWarmupTests(_Case):
    def _cladx(self, *argv) -> str:
        import cladx

        buf = io.StringIO()
        with redirect_stdout(buf), mock.patch.object(cladx, "_accounts", return_value=self.snaps):
            cladx.main(list(argv))
        return buf.getvalue()

    def test_now_uses_given_accounts(self):
        with mock.patch.object(warmup, "warm_up", wraps=lambda refs, msg, timeout, **kw: [
                warmup.WarmResult(key="PRO", name="PRO", ok=True, code="ok", reply=msg)]) as wu:
            out = self._cladx("warmup", "now", "--accounts", "PRO")
        self.assertEqual(wu.call_args.args[0], ["PRO"])
        self.assertIn("PRO", out)
        self.assertIn("ok", out)

    def test_schedule_status_and_unschedule(self):
        with mock.patch.object(warmup, "create_task") as create, \
                mock.patch.object(warmup, "remove_task", return_value=True) as remove, \
                mock.patch.object(warmup, "task_status", return_value={"exists": False}):
            out = self._cladx("warmup", "schedule", "06:30", "--days", "weekdays", "--accounts", "MAX", "--wake")
            self.assertIn("06:30", out)
            create.assert_called_once()
            s = warmup.load_settings()
            self.assertEqual((s["time"], s["accounts"], s["wake"], s["enabled"]), ("06:30", ["MAX"], True, True))
            status = json.loads(self._cladx("warmup", "status", "--json"))
            self.assertEqual(status["accounts"], ["MAX"])
            self.assertEqual(status["time"], "06:30")
            self.assertIn("not registered", self._cladx("warmup", "status"))
            self.assertIn("removed", self._cladx("warmup", "unschedule"))
            remove.assert_called_once()
            self.assertFalse(warmup.load_settings()["enabled"])


class DialogTests(_Case):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_form_reads_back_and_main_stays_out_of_all(self):
        import warmup_dialog

        with mock.patch("studio_ui._account_icon", side_effect=Exception("no icons in tests"), create=True):
            dlg = warmup_dialog.WarmupDialog(self.snaps)
        self.assertEqual(dlg.chosen_accounts(), [warmup.ALL])
        dlg.all_isolated.setChecked(False)
        for row in dlg.rows:
            row.check.setChecked(row.snap.key in ("Main", "MAX"))
        s = dlg.form_settings()
        self.assertEqual(s["accounts"], ["Main", "MAX"])
        self.assertFalse(s["per_account"])
        dlg.per_account.setChecked(True)
        from PySide6.QtCore import QTime

        dlg.time.setTime(QTime(23, 30))
        dlg._on_spread()
        s = dlg.form_settings()
        self.assertTrue(s["per_account"])
        self.assertEqual([s["times"]["Main"], s["times"]["MAX"]], ["23:30", "00:30"])
        self.assertEqual(warmup.schedule_times(warmup._clean_settings(s)), ["00:30", "23:30"])
        self.assertEqual(s["days"], list(warmup.DAYS))
        self.assertIn("هلا", dlg.preview.text())
        dlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
