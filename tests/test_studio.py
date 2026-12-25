# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for Claude Account Studio (core safety, OAuth usage, session relay, UI)."""
from __future__ import annotations

import sys
import base64
import datetime
import json
import os
import sqlite3
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import engine
import i18n
import studio_core
import taskbar_tagger
import usage

i18n.set_language("ar", persist=False)   # the expected strings are the Arabic source text


def _no_first_run(module):
    """For building a main window: its timers open the welcome guide and the question about reports a
    second or more later, in whichever test runs by then, and that one then waits for a click for ever."""
    window = module.StudioWindow if hasattr(module, "StudioWindow") else module.StudioQuickWindow
    return mock.patch.multiple(window, _maybe_welcome=lambda _self: None, _check_reports=lambda _self: None)


class StudioCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.patches = [
            mock.patch.object(engine, "PROJECT_DIR", self.root),
            mock.patch.object(engine, "RUNTIME_DIR", self.root / "data"),
            mock.patch.object(engine, "STATE_FILE", self.root / "data" / "state.json"),
            mock.patch.object(engine, "PROFILES_DIR", self.root / engine.CLAUDE.profiles_dirname),
            mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "data" / "studio_meta.json"),
            mock.patch.object(usage, "_CACHE_FILE", self.root / "data" / "usage_cache.json"),
        ]
        for p in self.patches:
            p.start()
        studio_core._LAST_OAUTH_FETCH.clear()
        self.addCleanup(self._stop_patches)

    def _stop_patches(self) -> None:
        for p in reversed(self.patches):
            p.stop()
        self.temp_dir.cleanup()

    def test_main_account_is_strictly_protected(self) -> None:
        with self.assertRaises(ValueError):
            studio_core.safe_delete_profile(studio_core.MAIN_KEY)
        with self.assertRaises(ValueError):
            studio_core.safe_rename_profile(studio_core.MAIN_KEY, "Other")
        with self.assertRaises(ValueError):
            studio_core.create_safe_profile(studio_core.MAIN_KEY)

    def test_never_uses_risky_default_slot_stash(self) -> None:
        core_src = (Path(__file__).resolve().parent.parent / "app" / "studio_core.py").read_text("utf-8")
        ui_src = (Path(__file__).resolve().parent.parent / "app" / "studio_ui.py").read_text("utf-8")
        self.assertNotIn("stash_default_slot", core_src)
        self.assertNotIn("adopt_default_into", core_src)
        self.assertNotIn("stash_default_slot", ui_src)
        self.assertNotIn("adopt_default_into", ui_src)

    def test_running_profile_cannot_be_deleted_or_renamed(self) -> None:
        studio_core.create_safe_profile("Work", "#2563EB")
        with mock.patch.object(engine, "running_profiles", return_value={"Work": [99999]}):
            with self.assertRaises(RuntimeError):
                studio_core.safe_delete_profile("Work")
            with self.assertRaises(RuntimeError):
                studio_core.safe_rename_profile("Work", "Work2")

    def test_launch_with_callback_validates_protocol_and_isolates_profile(self) -> None:
        studio_core.create_safe_profile("Work")
        with self.assertRaises(ValueError):
            studio_core.launch_with_callback("Work", "https://evil.example/")
        with self.assertRaises(ValueError):
            studio_core.launch_with_callback("Work", "claude://auth bad spaces")

        fake_exe = self.root / "Claude_18.0_x64__pzs8sxrjxfjjc" / "app" / "claude.exe"
        fake_exe.parent.mkdir(parents=True)
        fake_exe.write_bytes(b"")

        with (
            mock.patch.object(engine, "find_app_exe", return_value=fake_exe),
            mock.patch.object(studio_core.detached, "spawn") as popen,      # its own program, not our child
        ):
            studio_core.launch_with_callback("Work", "https://claude.ai/magic-link?client=desktop_app#tok123:dGVzdEBleGFtcGxlLmNvbQ==")
            self.assertEqual(popen.call_count, 1)
            self.assertEqual(
                popen.call_args[0][0][3],
                "claude://claude.ai/magic-link?client=desktop_app#tok123:dGVzdEBleGFtcGxlLmNvbQ==",
            )

            popen.reset_mock()
            studio_core.launch_with_callback("Work", "claude://oauth/callback?code=abc123")
            popen.assert_called_once()
            args, kwargs = popen.call_args
            cmd = args[0]
            self.assertEqual(cmd[0], str(fake_exe))
            self.assertTrue(cmd[1].startswith("--user-data-dir="))
            self.assertEqual(cmd[2], "--")
            self.assertEqual(cmd[3], "claude://oauth/callback?code=abc123")
            self.assertIn("Work", args[1]["LOCALAPPDATA"])               # each account its own LOCALAPPDATA

    def test_detect_signed_in_hint_locked_without_oauth_is_false(self) -> None:
        prof = studio_core.create_safe_profile("EmptyRunning")
        with mock.patch.object(usage, "_read_session", return_value=("locked", None, None)):
            self.assertFalse(studio_core.detect_signed_in_hint(prof))

    def test_oauth_token_cache_v2_dpapi_round_trip(self) -> None:
        prof = studio_core.create_safe_profile("Work")
        blob_plain = json.dumps({"grant": {"token": "sk-ant-oat-test-123"}}).encode("utf-8")
        protected = usage._dpapi_protect(blob_plain)
        (prof / "Local State").write_text(
            json.dumps({"os_crypt": {"encrypted_key": base64.b64encode(b"DPAPI" + usage._dpapi_protect(os.urandom(32))).decode()}}),
            encoding="utf-8",
        )
        (prof / "config.json").write_text(
            json.dumps({"oauth:tokenCacheV2": base64.b64encode(protected).decode()}),
            encoding="utf-8",
        )
        tok = studio_core.read_oauth_token(prof)
        self.assertEqual(tok, "sk-ant-oat-test-123")

        with mock.patch.object(
            studio_core,
            "_oauth_get_json",
            side_effect=[
                ({"account": {"email": "work@example.com"}}, 200),
                (
                    {
                        "five_hour": {"utilization": 42.0, "resets_at": "2099-01-01T00:00:00+00:00"},
                        "seven_day": {"utilization": 15.0, "resets_at": "2099-01-05T00:00:00+00:00"},
                    },
                    200,
                ),
            ],
        ):
            ok, email, rows, err = studio_core.fetch_oauth_usage(prof)
            self.assertTrue(ok)
            self.assertEqual(email, "work@example.com")
            self.assertEqual(err, "")
            self.assertEqual(rows[0][:2], ("5h", 42.0))
            self.assertEqual(rows[1][:2], ("7d", 15.0))

        # Cooldown serves cached usage without hitting the network again, and 429 falls back gracefully
        with mock.patch.object(studio_core, "_oauth_get_json", side_effect=AssertionError("should use cooldown")):
            ok2, email2, rows2, err2 = studio_core.fetch_oauth_usage(prof)
            self.assertTrue(ok2)
            self.assertEqual(email2, "work@example.com")
            self.assertEqual(rows2[0][:2], ("5h", 42.0))

        with mock.patch.object(studio_core, "_oauth_get_json", side_effect=[(None, 429), (None, 429)]):
            ok3, _, rows3, err3 = studio_core.fetch_oauth_usage(prof, bypass_cooldown=True)
            self.assertTrue(ok3)
            self.assertEqual(err3, "")
            self.assertEqual(rows3[0][:2], ("5h", 42.0))

    def test_timestamp_ms_formatting_and_archived_filtering(self) -> None:
        txt, sort_val = studio_core.format_session_timestamp(1796314516292)
        self.assertRegex(txt, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
        self.assertGreater(sort_val, 1_700_000_000)

        relaunch = studio_core._relaunch_cmd_for_profile("Work 2")
        self.assertTrue(relaunch.endswith('--open-account "Work 2"'), relaunch)

    def test_compact_relay_code_session_distills_bloat_and_preserves_main(self) -> None:
        main_dir = self.root / "MainSlot"
        main_sess_dir = main_dir / "claude-code-sessions" / "acct-a" / "org-a"
        main_sess_dir.mkdir(parents=True)

        work_prof = studio_core.create_safe_profile("Work", "#2563EB")
        work_sess_dir = work_prof / "claude-code-sessions" / "acct-b" / "org-b"
        work_sess_dir.mkdir(parents=True)
        (work_prof / "config.json").write_text(json.dumps({"lastKnownAccountUuid": "acct-b"}), encoding="utf-8")

        projects_root = self.root / "claude_projects"
        proj_dir = projects_root / "C--Demo-Proj"
        proj_dir.mkdir(parents=True)
        raw_cli_id = "11111111-1111-4111-8111-111111111111"
        raw_jsonl = proj_dir / f"{raw_cli_id}.jsonl"
        bloat_dump = "BIG_TOOL_DUMP " * 400
        records = [
            {
                "type": "system",
                "subtype": "compact_boundary",
                "parentUuid": None,
                "uuid": "bnd-1",
                "cwd": r"C:\Demo\Proj",
                "sessionId": raw_cli_id,
                "version": "2.1.334",
            },
            {
                "type": "user",
                "isCompactSummary": True,
                "parentUuid": "old-0",
                "uuid": "sum-1",
                "cwd": r"C:\Demo\Proj",
                "sessionId": raw_cli_id,
                "message": {
                    "role": "user",
                    "content": (
                        "This session is being continued from a previous conversation that ran out of context.\n"
                        "<system-reminder><tools-used-before-summary>Read,Bash</tools-used-before-summary></system-reminder>\n"
                        "Summary:\n1. Intent: Fix bug #1 safely.\n"
                        f"If you need specific details from before compaction, read the full transcript at: {raw_jsonl}\n"
                        "Continue the conversation from where it left off."
                    ),
                },
            },
            {
                "type": "user",
                "uuid": "u-tool",
                "cwd": r"C:\Demo\Proj",
                "sessionId": raw_cli_id,
                "message": {"role": "user", "content": [{"type": "tool_result", "content": bloat_dump}]},
            },
            {
                "type": "assistant",
                "uuid": "a-final",
                "cwd": r"C:\Demo\Proj",
                "sessionId": raw_cli_id,
                "message": {
                    "role": "assistant",
                    "model": "claude-opus-5-5",
                    "content": [
                        {"type": "thinking", "thinking": "SECRET_LONG_THINKING " * 100},
                        {"type": "text", "text": "النتيجة النهائية جاهزة: أبدأ بالإصلاح؟"},
                    ],
                    "usage": {
                        "input_tokens": 2,
                        "cache_creation_input_tokens": 500,
                        "cache_read_input_tokens": 209000,
                    },
                },
            },
        ]
        raw_jsonl.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
        src_meta_file = main_sess_dir / "local_aaaa.json"
        src_meta_file.write_text(
            json.dumps(
                {
                    "sessionId": "local_aaaa",
                    "cliSessionId": raw_cli_id,
                    "title": "مشروع تجريبي",
                    "cwd": r"C:\Demo\Proj",
                    "lastActivityAt": 1796314516292,
                    "model": "claude-opus-5-5",
                    "effort": "high",
                    "bridgeSessionIds": ["session_old"],
                    "remoteMcpServersConfig": [{"name": "unused"}],
                    "lastAssistantUuid": "a-final",
                }
            ),
            encoding="utf-8",
        )

        with (
            mock.patch.object(studio_core, "_PROJECTS_ROOT", projects_root),
            mock.patch.object(engine, "default_slot_dir", return_value=main_dir),
            mock.patch.object(studio_core, "map_running_profiles", return_value=({}, [], {})),
            mock.patch.object(studio_core, "find_profile_windows", return_value={}),
        ):
            sessions = studio_core.list_code_sessions(include_metrics=True)
            self.assertEqual(len(sessions), 1)
            self.assertEqual(sessions[0].raw_tokens, 209502)

            res = studio_core.compact_relay_code_session(
                sessions[0], "Work", model_override="claude-sonnet-5-5", effort_override="medium"
            )
            self.assertEqual(res["status"], "copied")
            self.assertEqual(res["model"], "claude-sonnet-5-5")
            self.assertEqual(res["effort"], "medium")
            self.assertLess(res["distilled_est_tokens"], 500)

            dest_meta = json.loads(Path(res["dest_file"]).read_text(encoding="utf-8"))
            self.assertEqual(dest_meta["compactSourceCliId"], raw_cli_id)
            self.assertEqual(dest_meta["bridgeSessionIds"], [])
            self.assertNotIn("remoteMcpServersConfig", dest_meta)
            self.assertNotEqual(dest_meta["cliSessionId"], raw_cli_id)

            new_jsonl = Path(res["cli_jsonl"]).read_text(encoding="utf-8")
            self.assertNotIn("BIG_TOOL_DUMP", new_jsonl)
            self.assertNotIn("SECRET_LONG_THINKING", new_jsonl)
            self.assertNotIn("read the full transcript at:", new_jsonl)
            self.assertNotIn("<tools-used-before-summary>", new_jsonl)
            self.assertIn("النتيجة النهائية جاهزة", new_jsonl)
            self.assertIn('"accountUuid": "acct-b"', new_jsonl)

            # Second attempt deduplicates cleanly even if Claude Desktop strips custom JSON keys
            stripped = json.loads(Path(res["dest_file"]).read_text(encoding="utf-8"))
            stripped.pop("compactSourceCliId", None)
            stripped.pop("distilledEstTokens", None)
            Path(res["dest_file"]).write_text(json.dumps(stripped), encoding="utf-8")
            res2 = studio_core.compact_relay_code_session(sessions[0], "Work")
            self.assertEqual(res2["status"], "already_exists")
            self.assertEqual(res2["dest_file"], res["dest_file"])
            self.assertTrue(res2["title"].startswith("مشروع تجريبي"))
            self.assertFalse(res2["existing_archived"])
            self.assertFalse(res2["existing_stale"])        # the source has not moved on since the copy

            # The source keeps going and the old copy gets archived: the answer says both, and
            # force writes a fresh copy beside it instead of refusing.
            Path(res["dest_file"]).parent.joinpath("archived-sessions.idx").write_text(
                json.dumps({"v": 1, "archived": [Path(res["dest_file"]).stem]}), encoding="utf-8")
            later = replace(sessions[0], sort_ts=time.time() + 3600)
            res3 = studio_core.compact_relay_code_session(later, "Work")
            self.assertEqual(res3["status"], "already_exists")
            self.assertTrue(res3["existing_archived"])
            self.assertTrue(res3["existing_stale"])
            res4 = studio_core.compact_relay_code_session(later, "Work", force=True)
            self.assertEqual(res4["status"], "copied")
            self.assertNotEqual(res4["dest_file"], res["dest_file"])
            self.assertTrue(Path(res["dest_file"]).is_file())  # the old copy is left alone
            all_after = studio_core.list_code_sessions(include_metrics=True)
            work_sess = next(s for s in all_after if s.source_key == "Work")
            self.assertTrue(work_sess.is_compact)
            self.assertGreater(work_sess.raw_tokens, 0)
            self.assertTrue(raw_jsonl.is_file())

            # Opened through the resume link: only the conversation is written. The target's
            # Claude Desktop adds the entry itself, under the name dest_file gives.
            entries_before = sorted(p.name for p in work_sess_dir.glob("local_*.json"))
            res5 = studio_core.compact_relay_code_session(later, "Work", force=True, write_entry=False)
            self.assertEqual(res5["status"], "copied")
            self.assertEqual(sorted(p.name for p in work_sess_dir.glob("local_*.json")), entries_before)
            self.assertEqual(Path(res5["dest_file"]).name, f"local_{res5['cli']}.json")
            self.assertFalse(Path(res5["dest_file"]).exists())
            self.assertEqual(res5["entry"]["sessionId"], f"local_{res5['cli']}")   # matches Desktop's own name
            self.assertTrue(studio_core.write_relay_entry(res5))                   # the fallback
            self.assertEqual(json.loads(Path(res5["dest_file"]).read_text(encoding="utf-8"))["cliSessionId"],
                             res5["cli"])
            self.assertEqual(Path(res5["cli_jsonl"]).stem, res5["cli"])
            self.assertTrue(Path(res5["cli_jsonl"]).is_file())
            self.assertIn('"accountUuid": "acct-b"', Path(res5["cli_jsonl"]).read_text(encoding="utf-8"))
            self.assertTrue(src_meta_file.is_file())

    def test_rename_and_delete_migrate_or_clean_metadata(self) -> None:
        studio_core.create_safe_profile("OldName", "#10B981")
        studio_core.set_profile_alias("OldName", "الشغل")
        ico_old = studio_core._icon_cache_path("OldName")
        ico_old.parent.mkdir(parents=True, exist_ok=True)
        ico_old.write_bytes(b"icon")

        with mock.patch.object(engine, "running_profiles", return_value={}):
            studio_core.safe_rename_profile("OldName", "NewName")
        self.assertEqual(studio_core.get_profile_color("NewName"), "#10B981")
        self.assertEqual(studio_core.get_profile_alias("NewName"), "الشغل")
        self.assertFalse(ico_old.exists())
        meta = studio_core.load_studio_meta()
        self.assertNotIn("OldName", meta.get("colors", {}))
        self.assertNotIn("OldName", meta.get("aliases", {}))

        with mock.patch.object(engine, "running_profiles", return_value={}):
            studio_core.safe_delete_profile("NewName")
        meta2 = studio_core.load_studio_meta()
        self.assertNotIn("NewName", meta2.get("colors", {}))
        self.assertNotIn("NewName", meta2.get("aliases", {}))

    def test_deleting_an_account_keeps_the_sessions_it_started_for_its_tokens(self) -> None:
        studio_core.create_safe_profile("Work")

        def entry(cli: str, key: str, name: str):
            return SimpleNamespace(cli_session_id=cli, source_key=key, source_name=name,
                                   filename=f"local_{cli}.json", file_path=Path(f"C:/p/{key}/local_{cli}.json"))

        sessions = [entry("c2", "Work", "الشغل"), entry("c1", "Work", "الشغل"), entry("c3", "PRO", "PRO")]
        with mock.patch.object(engine, "running_profiles", return_value={}),                 mock.patch.object(studio_core, "list_code_sessions", return_value=sessions):
            studio_core.safe_delete_profile("Work")
        kept = studio_core.removed_accounts()
        self.assertEqual(list(kept), ["Work"])
        self.assertEqual((kept["Work"]["name"], kept["Work"]["sessions"]), ("الشغل", ["c1", "c2"]))
        self.assertFalse(engine._profile_path("Work").exists())

    def test_an_account_can_use_its_own_picture(self) -> None:
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])   # a widget app: a later test makes windows
        studio_core.create_safe_profile("Work", "#10B981")
        src = self.root / "photo.bmp"
        photo = QImage(300, 200, QImage.Format.Format_RGB32)
        photo.fill(QColor("#2563EB"))
        self.assertTrue(photo.save(str(src), "BMP"))
        theme_tile = studio_core.profile_icon_png("Work")

        with mock.patch.object(studio_core, "stamp_open_account_windows"):
            path = studio_core.set_profile_picture("Work", src)
        self.assertEqual(studio_core.profile_icon_png("Work"), path)
        tile = QImage(str(path))
        self.assertEqual((tile.width(), tile.height()), (256, 256))
        self.assertEqual(tile.pixelColor(0, 0).alpha(), 0)            # rounded like the theme tiles
        self.assertEqual(tile.pixelColor(128, 128).name(), "#2563eb")  # the middle of the photo

        icon = studio_core.ensure_profile_icon("Work")                 # the taskbar icon follows it
        self.assertTrue(icon.is_file())

        with mock.patch.object(studio_core, "stamp_open_account_windows"):
            self.assertTrue(studio_core.clear_profile_picture("Work"))
            self.assertFalse(studio_core.clear_profile_picture("Work"))
        self.assertEqual(studio_core.profile_icon_png("Work"), theme_tile)
        self.assertFalse(icon.exists())                                # rebuilt from the theme next time

        bad = self.root / "notes.png"
        bad.write_text("not a picture", encoding="utf-8")
        with self.assertRaises(ValueError):
            studio_core.set_profile_picture("Work", bad)

    def test_a_new_colour_is_a_new_icon_file(self) -> None:
        # Windows caches taskbar and shortcut icons by path: the same path kept the old colour
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])   # a widget app: a later test makes windows
        studio_core.create_safe_profile("Work", "#2563EB")
        blue = studio_core.ensure_profile_icon("Work")
        self.assertTrue(blue.is_file())
        self.assertEqual(studio_core.ensure_profile_icon("Work"), blue)          # built once per look
        with mock.patch.object(studio_core, "stamp_open_account_windows"):
            studio_core.set_profile_color("Work", "#10B981")
        green = studio_core.ensure_profile_icon("Work")
        self.assertNotEqual(green, blue)
        self.assertTrue(green.is_file())
        self.assertFalse(blue.exists())                                          # the old look is gone
        self.assertEqual(green.parent, blue.parent)
        self.assertTrue(green.name.startswith("Work.") and green.suffix == ".ico")

    def test_taskbar_letters_come_from_the_name(self) -> None:
        cases = {"Work Team": "WT", "NightShift": "NS", "Max6": "M6", "Meridian": "Me",
                 "dana7@example.com": "D7", "work_laptop": "WL", "x": "X", "": ""}
        for name, want in cases.items():
            self.assertEqual(taskbar_tagger.badge_text(name), want, name)

    def test_renaming_an_account_gives_its_icon_new_letters(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])   # a widget app: a later test makes windows
        studio_core.create_safe_profile("Work", "#2563EB")
        self.assertEqual(studio_core.profile_badge_text("Work"), "")            # off until switched on
        studio_core.set_studio_pref(studio_core.TASKBAR_BADGE_PREF, True)
        before = studio_core.ensure_profile_icon("Work")
        self.assertEqual(studio_core.profile_badge_text("Work"), "Wo")
        with mock.patch.object(studio_core, "stamp_open_account_windows") as restamp:
            studio_core.set_profile_alias("Work", "Night Shift")
        restamp.assert_called_once_with("Work")
        self.assertEqual(studio_core.profile_badge_text("Work"), "NS")
        after = studio_core.ensure_profile_icon("Work")
        self.assertNotEqual(after, before)                      # a new file: Windows reads it fresh
        studio_core.set_studio_pref(studio_core.TASKBAR_BADGE_PREF, False)
        self.assertEqual(studio_core.profile_badge_text("Work"), "")
        self.assertNotEqual(studio_core.ensure_profile_icon("Work"), after)

    def test_the_picture_follows_a_rename_and_goes_with_the_account(self) -> None:
        studio_core.create_safe_profile("Old", "#10B981")
        pic = studio_core.profile_picture_path("Old")
        pic.parent.mkdir(parents=True, exist_ok=True)
        pic.write_bytes(b"png")
        with mock.patch.object(engine, "running_profiles", return_value={}):
            studio_core.safe_rename_profile("Old", "New")
        self.assertFalse(pic.exists())
        self.assertIsNotNone(studio_core.profile_picture("New"))
        with mock.patch.object(engine, "running_profiles", return_value={}):
            studio_core.safe_delete_profile("New")
        self.assertIsNone(studio_core.profile_picture("New"))

    def test_main_can_have_a_picture_without_touching_its_profile(self) -> None:
        pic = studio_core.profile_picture_path(studio_core.MAIN_KEY)
        self.assertEqual(pic.parent, engine.RUNTIME_DIR / "pictures")
        pic.parent.mkdir(parents=True, exist_ok=True)
        pic.write_bytes(b"png")
        self.assertEqual(studio_core.profile_icon_png(studio_core.MAIN_KEY), pic)

    def test_the_account_menu_offers_a_picture_and_the_way_back(self) -> None:
        from types import SimpleNamespace
        from PySide6.QtWidgets import QApplication
        import studio_quick

        QApplication.instance() or QApplication([])
        snap = studio_core.AccountSnapshot(key="Work", display_name="Work", is_main=False, profile_dir=None,
                                           userdata_dir=None, color_hex="#2563EB")
        seen: list[str] = []
        fake = SimpleNamespace(
            _snapshots=[snap], _menu=lambda: mock.MagicMock(),
            _add=lambda _m, _icon, _color, text, _slot, art="": seen.append(text),
            **{name: (lambda *_a: None) for name in (
                "_on_open_relay", "_on_change_alias", "_on_change_note", "_on_set_subscription_end",
                "_on_change_color", "_on_change_picture", "_on_clear_picture", "_on_signin_helper",
                "_on_rename_profile", "_on_open_folder", "_on_close_account", "_on_delete_profile",
                "add_move_all_menu", "_on_open_move_settings")})
        with mock.patch.object(studio_quick, "QCursor"):
            studio_quick.StudioQuickWindow._show_account_menu(fake, "Work")
            self.assertIn("صورة الحساب…", seen)
            self.assertNotIn("إرجاع الصورة الأصلية", seen)
            pic = studio_core.profile_picture_path("Work")
            pic.parent.mkdir(parents=True, exist_ok=True)
            pic.write_bytes(b"png")
            seen.clear()
            studio_quick.StudioQuickWindow._show_account_menu(fake, "Work")
            self.assertIn("إرجاع الصورة الأصلية", seen)
        url = studio_quick._icon_url(snap)                  # a new picture is never served from QML's cache
        self.assertIn("pictures", url)
        self.assertRegex(url, r"\?v=\d+$")

    def test_bottleneck_and_pick_best_account(self) -> None:
        s_weekly_capped = studio_core.AccountSnapshot(
            key="capped@example.com",
            display_name="capped",
            is_main=False,
            profile_dir=None,
            userdata_dir=None,
            color_hex="#EF4444",
            signed_in=True,
            rows=[("5h", 0.0, ""), ("7d", 99.0, "2026-12-05T00:00:00Z")],
        )
        s_ready = studio_core.AccountSnapshot(
            key="ready@example.com",
            display_name="ready",
            is_main=False,
            profile_dir=None,
            userdata_dir=None,
            color_hex="#2563EB",
            signed_in=True,
            rows=[("5h", 25.0, ""), ("7d", 15.0, "")],
        )
        worst, lbl, _ = studio_core.account_bottleneck(s_weekly_capped)
        self.assertEqual((worst, lbl), (99.0, "7d"))
        best = studio_core.pick_best_account([s_weekly_capped, s_ready])
        self.assertIsNotNone(best)
        self.assertEqual(best.key, "ready@example.com")

    def test_focus_minimizes_others_when_enabled(self) -> None:
        fake_user32 = mock.MagicMock()
        fake_user32.IsWindow.return_value = True
        fake_user32.IsIconic.return_value = False
        windows = {studio_core.MAIN_KEY: [101], "Work": [202]}
        with (
            mock.patch.object(studio_core, "_USER32", fake_user32),
            mock.patch.object(studio_core, "find_profile_windows", return_value=windows),
            mock.patch.object(studio_core, "focus_hwnd", return_value=True),
            mock.patch.object(studio_core, "_stamp_open_windows"),
        ):
            res = studio_core.focus_or_launch_account("Work", minimize_others=True)
            self.assertEqual(res, "focused")
            fake_user32.ShowWindow.assert_called_once_with(101, studio_core._SW_MINIMIZE)

    def test_inspect_cli_session_metrics_scans_beyond_first_chunk(self) -> None:
        projects_root = self.root / "projects"
        proj_dir = projects_root / "C--Big"
        proj_dir.mkdir(parents=True)
        cid = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        jl = proj_dir / f"{cid}.jsonl"
        head = json.dumps(
            {"type": "assistant", "message": {"usage": {"input_tokens": 3, "cache_read_input_tokens": 85000}}}
        )
        pad_rec = json.dumps({"type": "api-request-blob", "blob": "X" * 50000})
        jl.write_text("\n".join([head] + [pad_rec] * 8) + "\n", encoding="utf-8")
        with mock.patch.object(studio_core, "_PROJECTS_ROOT", projects_root):
            size, tokens, found = studio_core.inspect_cli_session_metrics(cid, r"C:\Big")
            self.assertEqual(found, jl)
            self.assertGreater(size, 300000)
            self.assertEqual(tokens, 85003)

    def test_badge_numbers_are_stable_and_reuse_the_lowest_free(self) -> None:
        self.assertEqual(studio_core.get_profile_badge(studio_core.MAIN_KEY), 1)
        self.assertEqual(studio_core.get_profile_badge("A"), 2)
        self.assertEqual(studio_core.get_profile_badge("B"), 3)
        self.assertEqual(studio_core.get_profile_badge("A"), 2)          # kept, not recounted
        studio_core._cleanup_profile_meta("A")
        self.assertEqual(studio_core.get_profile_badge("C"), 2)          # freed number reused
        self.assertEqual(studio_core.get_profile_badge("B"), 3)

    def test_rename_keeps_the_badge_number(self) -> None:
        studio_core.create_safe_profile("First")
        studio_core.create_safe_profile("Second")
        n = studio_core.get_profile_badge("Second")
        with mock.patch.object(engine, "running_profiles", return_value={}):
            studio_core.safe_rename_profile("Second", "Renamed")
        self.assertEqual(studio_core.get_profile_badge("Renamed"), n)
        self.assertNotIn("Second", studio_core.load_studio_meta().get("badges", {}))

    def test_accounts_take_the_themes_in_order(self) -> None:
        themes = [hx for _, hx in taskbar_tagger.THEMES]
        self.assertEqual(studio_core.suggest_new_profile_color(), themes[0])
        studio_core.create_safe_profile("A")
        studio_core.create_safe_profile("B")
        self.assertEqual(studio_core.get_profile_color("A"), themes[0])
        self.assertEqual(studio_core.get_profile_color("B"), themes[1])
        self.assertEqual(studio_core.get_profile_theme(studio_core.MAIN_KEY), "claude")
        self.assertEqual(studio_core.get_profile_color(studio_core.MAIN_KEY), taskbar_tagger.CLAUDE_COLOR)
        self.assertEqual(studio_core.suggest_new_profile_color(), themes[2])
        legacy = [hx for _, hx in taskbar_tagger.LEGACY_THEMES]          # an account with no saved colour
        for n in range(2, 2 + 2 * len(legacy)):                           # keeps its number's theme of the
            self.assertEqual(studio_core.theme_color_for_number(n), legacy[(n - 2) % len(legacy)])   # first six

    def test_older_colours_snap_to_the_nearest_theme(self) -> None:
        self.assertEqual(taskbar_tagger.theme_for_color("#EF4444"), "red")
        self.assertEqual(taskbar_tagger.theme_for_color("#3B82F6"), "blue")
        self.assertEqual(taskbar_tagger.theme_for_color("#8B5CF6"), "purple")
        self.assertEqual(taskbar_tagger.theme_for_color("#FFFFFF"), "white")
        self.assertEqual(taskbar_tagger.theme_for_color("#000000"), "black")
        self.assertEqual(studio_core.set_profile_color("Work", "#EF4444"), taskbar_tagger.theme_color("red"))
        self.assertEqual(studio_core.get_profile_theme("Work"), "red")

    @unittest.skipUnless(all(taskbar_tagger.theme_png(n) for n, _ in taskbar_tagger.THEMES), "theme art missing")
    def test_theme_icon_and_card_png(self) -> None:
        for name, _ in taskbar_tagger.THEMES:
            ico = self.root / f"{name}.ico"
            taskbar_tagger.generate_profile_icon("Work", None, ico, theme=name)
            data = ico.read_bytes()
            self.assertEqual(data[:4], b"\x00\x00\x01\x00")
            self.assertEqual(int.from_bytes(data[4:6], "little"), 9)       # 16..256 px frames
        studio_core.set_profile_color("Work", taskbar_tagger.theme_color("green"))
        self.assertEqual(studio_core.profile_icon_png("Work"), taskbar_tagger.theme_png("green"))

    def test_icon_generation_and_tagger_compile(self) -> None:
        ico = self.root / "test.ico"
        taskbar_tagger.generate_profile_icon("Work", "#2563EB", ico)
        self.assertTrue(ico.is_file())
        data = ico.read_bytes()
        self.assertGreater(len(data), 100)
        self.assertEqual(data[:4], b"\x00\x00\x01\x00")

        exe = taskbar_tagger.ensure_tagger_exe()
        self.assertIsNotNone(exe)
        self.assertTrue(exe.is_file())

        studio_ico = studio_core.ensure_studio_app_ico()
        self.assertTrue(studio_ico.is_file())
        self.assertEqual(studio_ico.read_bytes()[:4], b"\x00\x00\x01\x00")

    def test_pyside6_ui_instantiation_offscreen(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import time
        from PySide6.QtWidgets import QApplication
        import studio_ui
        import studio_widgets
        import svg_icons

        app = QApplication.instance() or QApplication([])
        self.assertFalse(svg_icons.svg_icon("refresh", "#E2E8F0", 16, 45).isNull())
        self.assertFalse(studio_widgets.build_studio_app_icon().isNull())

        main_dir = self.root / "MainSlot"
        main_dir.mkdir(parents=True)
        studio_core.create_safe_profile("Work", "#2563EB")

        with mock.patch.object(engine, "default_slot_dir", return_value=main_dir), mock.patch.object(
            studio_core, "map_running_profiles", return_value=({}, [], {})
        ), mock.patch.object(studio_core, "find_profile_windows", return_value={}):
            with _no_first_run(studio_ui):
                win = studio_ui.StudioWindow(enable_tray=False)
            win._startup_timer.stop()
            win._quitting = True
            deadline = time.monotonic() + 5.0
            while win._refresh_thread is not None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.02)
            self.assertGreaterEqual(len(win._snapshots), 2)
            # Render cards with live-like quota arcs and recommended state
            win._snapshots[1].signed_in = True
            win._snapshots[1].running = True
            win._snapshots[1].rows = [("5h", 12.0, ""), ("7d", 8.0, "")]
            win._on_refresh_done(win._snapshots, True)
            win.floating.update_accounts(win._snapshots)
            win.floating.place_smartly()
            self.assertEqual(win._focus_chk.isChecked(), True)
            self.assertEqual(win._best_key, "Work")
            chip, badge, _ = studio_ui._format_quota_chip(
                studio_core.AccountSnapshot(
                    key="x", display_name="x", is_main=False, profile_dir=None, userdata_dir=None,
                    color_hex="#2563EB", signed_in=True, rows=[("5h", 0.0, ""), ("7d", 99.0, "")],
                )
            )
            self.assertEqual(chip, "99% 7d")
            self.assertIn("ممتلئ", badge)
            # Hidden window: cards are deferred, then built on show (one per account on a grid)
            self.assertTrue(win._cards_dirty)
            self.assertEqual(win._cards, [])
            win.show()
            app.processEvents()
            self.assertEqual(len(win._cards), len(win._snapshots))
            # An unchanged poll must not rebuild the cards (RAM/CPU churn)
            before = list(win._cards)
            win._on_refresh_done(win._snapshots, False)
            self.assertEqual(win._cards, before)
            relay_dlg = studio_ui.SessionRelayDialog(win._snapshots, win)
            self.assertTrue(relay_dlg.archive_chk.isChecked())           # archiving the old one is on by default
            relay_dlg.archive_chk.setChecked(True)
            self.assertIs(studio_core.get_studio_pref("relay_archive_source"), True)
            for status in ("done", "pending", "main", "running"):
                self.assertTrue(studio_ui.archive_note(status, "Work"))
            relay_dlg.close()
            add_dlg = studio_ui.AddAccountDialog(win)
            add_dlg.close()
            win.close()
            app.processEvents()

    def test_buttons_with_nothing_to_do_yet_are_off(self) -> None:
        """A button that stays lit but does nothing (or only scolds after the click) reads as broken."""
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from types import SimpleNamespace

        from PySide6.QtCore import Qt
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication, QPushButton
        import studio_dialogs
        import studio_extras
        import studio_ui
        from i18n import tr

        app = QApplication.instance() or QApplication([])
        add = studio_ui.AddAccountDialog(None)
        self.assertFalse(add.launch_btn.isEnabled())                      # no name, nothing to create
        add.name_edit.setText("Work")
        self.assertTrue(add.launch_btn.isEnabled())
        self.assertTrue(add.signin_box.isHidden())                        # the link field waits for the window
        self.assertFalse(add.callback_btn.isEnabled())                    # no sign-in link pasted yet
        add.callback_edit.setText("https://claude.ai/magic-link#x")
        self.assertTrue(add.callback_btn.isEnabled())
        add.callback_edit.setText("  ")
        self.assertFalse(add.callback_btn.isEnabled())
        add.close()

        settings = studio_dialogs.SettingsDialog(None)
        unbind = next(b for b in settings.findChildren(QPushButton) if b.text() == tr('إلغاء الربط'))
        self.assertFalse(unbind.isEnabled())                             # nothing bound, nothing picked
        settings.close()

        snaps = [SimpleNamespace(key=k, display_name=k, userdata_dir=self.root / k, is_main=False, running=False)
                 for k in ("Work", "Dev")]
        with mock.patch.object(studio_ui, "_account_icon", return_value=QIcon()), \
                mock.patch.object(studio_extras.feats, "desktop_setup", return_value={"mcp": [], "extensions": []}), \
                mock.patch.object(studio_core, "_account_pids", return_value=[]):
            sync = studio_extras.SyncSetupDialog(snaps, None)
            self.assertTrue(sync.go.isEnabled())                          # Dev is ticked
            sync.targets.item(0).setCheckState(Qt.CheckState.Unchecked)
            self.assertFalse(sync.go.isEnabled())                         # nothing left to copy to
            sync.targets.item(0).setCheckState(Qt.CheckState.Checked)
            self.assertTrue(sync.go.isEnabled())
            sync.close()
        chip, _, _ = studio_ui._format_quota_chip(studio_core.AccountSnapshot(
            key="x", display_name="x", is_main=False, profile_dir=None, userdata_dir=None,
            color_hex="#2563EB", signed_in=True, rows=[("5h", 34.0, ""), ("7d", 20.0, "")]))
        self.assertEqual(chip, "34% 5h")                                  # every chip names its window
        app.processEvents()

    def test_relay_picker_shows_what_both_limits_have_left(self) -> None:
        """Session Relay's account picker shows the room left in the 5h and the 7d window, not only the fuller one."""
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
        import studio_widgets

        app = QApplication.instance() or QApplication([])
        self.assertEqual(studio_widgets.quota_windows([("5h", 49.0, "x"), ("30d", 5.0, "")]),
                         [("5h", 49.0, "x"), ("7d", None, "")])           # a window never read is None, not 0
        combo = studio_widgets.AccountQuotaCombo()
        combo.add_account(QIcon(), "Work", "Work", [("5h", 49.0, ""), ("7d", 100.0, "")])
        combo.add_account(QIcon(), "New", "New", [], "note")
        windows, note = combo.quota_of("Work")
        self.assertEqual([used for _, used, _ in windows], [49.0, 100.0])
        self.assertEqual(note, "")
        self.assertEqual(combo.itemText(0), "Work")                     # the name alone: type-ahead still finds it
        self.assertIn("%51", combo.toolTip())        # "%" first in Arabic: drawn "51%", with no direction mark
        self.assertIn("note", str(combo.itemData(1, Qt.ItemDataRole.ToolTipRole)))
        combo.resize(560, 36)
        self.assertFalse(combo.grab().isNull())                         # the closed box draws both rings
        combo.showPopup()
        app.processEvents()
        self.assertFalse(combo.view().grab().isNull())                  # ...and so does every row of the list
        combo.hidePopup()
        combo.close()
        app.processEvents()

    def test_quick_window_pushes_accounts_to_qml(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        import time
        from PySide6.QtWidgets import QApplication
        import studio_quick

        app = QApplication.instance() or QApplication([])
        main_dir = self.root / "MainSlot"
        main_dir.mkdir(parents=True)
        studio_core.create_safe_profile("Work", "#2563EB")
        import motion
        from PySide6.QtQuick import QQuickItem

        # motion off: it skips the opening reveal, and the header and the best-account bar used to wait
        # for that reveal's flag, so they stayed invisible on every launch (one window per suite: a
        # second QML window makes Qt abort at interpreter exit)
        with mock.patch.object(engine, "default_slot_dir", return_value=main_dir), mock.patch.object(
            studio_core, "map_running_profiles", return_value=({}, [], {})
        ), mock.patch.object(studio_core, "find_profile_windows", return_value={}),                 mock.patch.object(motion, "enabled", return_value=False):
            with _no_first_run(studio_quick):
                win = studio_quick.StudioQuickWindow(enable_tray=False)
            self.assertIsNone(win._view)                       # built on the first show, not before
            win._ensure_view()
            self.assertEqual([e.toString() for e in win._view.errors()], [])
            win._startup_timer.stop()
            win._quitting = True
            deadline = time.monotonic() + 5.0
            while win._refresh_thread is not None and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.02)
            win._snapshots[1].signed_in = True
            win._snapshots[1].rows = [("5h", 12.0, ""), ("7d", 8.0, "")]
            win._on_refresh_done(win._snapshots, True)
            # hidden: the QML model is not rebuilt until the window is shown
            self.assertTrue(win._cards_dirty)
            win.show()
            app.processEvents()
            for name in ("header", "banner"):
                item = win._view.rootObject().findChild(QQuickItem, name)
                self.assertIsNotNone(item, name)
                self.assertEqual(item.property("opacity"), 1.0, name)
            accounts = win.bridge.accounts
            # the account with room first; Main (not read yet) after it, while _snapshots keeps its order
            self.assertEqual([a["key"] for a in accounts], ["Work", win._snapshots[0].key])
            self.assertEqual(win._snapshots[1].key, "Work")
            work = next(a for a in accounts if a["key"] == "Work")
            self.assertTrue(work["best"])
            self.assertEqual([r["label"] for r in work["rings"]], ["5h", "7d"])
            self.assertIn("الانتقال إلى", win.bridge.bestButton)
            win._set_refreshing(True)
            self.assertTrue(win.bridge.refreshing)
            win._set_refreshing(False)
            # in the tray for a while: the QML view goes; showing the window builds it again, same data
            win._quitting = False                               # (set above to stop the refresh thread)
            win.hide()
            app.processEvents()
            win._unload_view()
            app.processEvents()
            self.assertIsNone(win._view)
            self.assertIsNone(win.centralWidget())
            self.assertTrue(win._today_timer.isActive())        # the tray's recent-sessions list stays fresh
            win.show()
            app.processEvents()
            self.assertIsNotNone(win._view)
            self.assertEqual([e.toString() for e in win._view.errors()], [])
            self.assertEqual([a["key"] for a in win.bridge.accounts], ["Work", win._snapshots[0].key])
            win.show()
            win._unload_view()                                  # never while it is on screen
            self.assertIsNotNone(win._view)
            # the history menu: each folder a submenu with every session in it, filled when it opens
            import studio_features
            from PySide6.QtCore import QPoint

            def entry(c, ts, cwd):
                return studio_core.CodeSessionEntry(source_key="Work", source_name="Work", account_uuid="", org_uuid="",
                                                    filename="f", file_path=Path("f"), cli_session_id=c, title=f"T-{c}",
                                                    cwd=cwd, last_activity="", sort_ts=ts)

            sessions = [entry("a", 30, r"C:\code\shop"), entry("b", 20, r"C:\code\shop"), entry("c", 10, r"C:\code\site")]
            folders = studio_features.recent_by_folder(sessions, {}, None)
            import glass

            with mock.patch.object(studio_core, "STUDIO_META_FILE", main_dir / "meta.json"),                     mock.patch.object(glass.GlassMenu, "popup"):                  # built, never put on screen
                win._recent_activity_menu(studio_features.recent_activity(sessions, {}, 46), QPoint(0, 0), folders)
                menu = win._activity_menu
                subs = [a.menu() for a in menu.actions() if a.menu()]
                shop = subs[0]
                self.assertIn("shop", shop.title())
                self.assertEqual([a.text() for a in shop.actions() if a.menu()], [])     # nothing built yet
                shop.aboutToShow.emit()
                titles = [a.text().strip("‫‬") for a in shop.actions() if a.menu()]
                self.assertTrue(titles[0].startswith("T-a") and titles[1].startswith("T-b"), titles)
                self.assertTrue(any(a.text() == i18n.tr('ثبّته في الأعلى') for a in shop.actions()))
                win._activity_menu = None
                menu.deleteLater()
                app.processEvents()
            win.close()
            app.processEvents()

    def test_every_ui_string_has_an_english_translation(self) -> None:
        import ast
        import re
        import i18n

        root = Path(__file__).resolve().parents[1] / "app"
        missing = []
        for name in ("studio_ui.py", "studio_quick.py", "studio_widgets.py", "studio_core.py", "studio_dialogs.py", "studio_extras.py", "studio_features.py", "limit_watch.py", "updates.py", "warmup_dialog.py", "token_dialog.py", "move_all.py", "tidy_sessions.py", "rescue.py"):
            tree = ast.parse((root / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args                         and isinstance(node.args[0], ast.Constant):
                    if node.args[0].value not in i18n.EN:
                        missing.append((name, node.lineno, node.args[0].value))
        for qml in (root / "qml").rglob("*.qml"):
            for text in re.findall(r'root\.t\("([^"]+)"\)', qml.read_text(encoding="utf-8")):
                if text not in i18n.EN:
                    missing.append((qml.name, 0, text))
        self.assertEqual(missing, [])

    def test_language_switch_translates_and_formats(self) -> None:
        import i18n

        try:
            i18n.set_language("en", persist=False)
            self.assertEqual(i18n.tr("مفتوح • {0} نوافذ", 3), "Open • 3 windows")
            self.assertEqual(i18n.tr("متاح ({0:.0f}% متبقي)", 38.6), "Available (39% left)")
            self.assertFalse(i18n.is_rtl())
            i18n.set_language("ar", persist=False)
            self.assertEqual(i18n.tr("مفتوح • {0} نوافذ", 3), "مفتوح • 3 نوافذ")
            self.assertTrue(i18n.is_rtl())
        finally:
            i18n.set_language("ar", persist=False)

    def test_a_filled_line_carries_no_direction_mark(self) -> None:
        """A mark is a letter the UI font lacks: drawing one makes Qt open every font on the PC."""
        import i18n

        try:
            i18n.set_language("ar", persist=False)
            self.assertEqual(i18n.tr("الجلسة «{0}» مفتوحة الآن في {1}.", "Meridian", "Work"),
                             "الجلسة «Meridian» مفتوحة الآن في Work.")
            i18n.set_language("en", persist=False)
            self.assertFalse(any(ch in i18n.tr("{0} hit its limit", "مشروع") for ch in "‎‏"))
        finally:
            i18n.set_language("ar", persist=False)

    def test_humanize_reset_ar_and_signature(self) -> None:
        import studio_ui
        import studio_widgets

        with mock.patch.object(usage, "humanize_reset", return_value="in 1d 4h 27m"):
            self.assertEqual(studio_widgets.humanize_reset_ar("x"), "بعد 1 ي  4 س  27 د")
        with mock.patch.object(usage, "humanize_reset", return_value="now"):
            self.assertEqual(studio_widgets.humanize_reset_ar("x"), "الآن")
        snap = studio_core.AccountSnapshot(
            key="a", display_name="a", is_main=False, profile_dir=None, userdata_dir=None,
            color_hex="#2563EB", rows=[("5h", 10.0, "r")],
        )
        sig = studio_ui._snapshots_signature([snap])
        snap.rows = [("5h", 10.04, "r")]
        self.assertEqual(sig, studio_ui._snapshots_signature([snap]))
        snap.running = True
        self.assertNotEqual(sig, studio_ui._snapshots_signature([snap]))

    def test_native_process_listing_matches_shape(self) -> None:
        import winproc

        rows = winproc.list_processes("python.exe")
        if rows is None:
            self.skipTest("native process API unavailable")
        self.assertTrue(any(pid == os.getpid() for pid, _, _, _ in rows))
        mine = next(r for r in rows if r[0] == os.getpid())
        self.assertTrue(mine[2].lower().endswith("python.exe"))
        self.assertIn("python", mine[3].lower())
        with mock.patch.object(winproc, "list_processes", return_value=None), mock.patch.object(
            studio_core.subprocess, "run", side_effect=OSError
        ):
            self.assertEqual(studio_core._all_claude_process_tree(), [])


class InheritedEnvTests(unittest.TestCase):
    def test_another_sessions_identity_is_never_forwarded(self):
        profile_local = str(engine.PROJECT_DIR / "ClaudeProfiles" / "other@example.com" / ".localappdata")
        env = {
            "CLAUDE_CODE_USER_EMAIL": "other@example.com",
            "CLAUDE_CODE_ACCOUNT_UUID": "uuid",
            "CLAUDE_AGENT_SDK_VERSION": "1",
            "CLAUDECODE": "1",
            "CLAUDE_PID": "42",
            "LOCALAPPDATA": profile_local,
            "CODEX_HOME": str(engine.PROJECT_DIR / "CodexProfiles" / "x" / ".codex"),
            "USERPROFILE": r"C:\Users\someone",
            "CLAUDE_CONFIG_DIR": r"C:\keep\me",
            "PATH": "p",
        }
        changed = studio_core.sanitize_inherited_env(env)
        self.assertEqual(env["LOCALAPPDATA"], str(Path(r"C:\Users\someone") / "AppData" / "Local"))
        self.assertNotIn("CODEX_HOME", env)
        for gone in ("CLAUDE_CODE_USER_EMAIL", "CLAUDE_CODE_ACCOUNT_UUID", "CLAUDE_AGENT_SDK_VERSION",
                     "CLAUDECODE", "CLAUDE_PID"):
            self.assertNotIn(gone, env)
        self.assertEqual(env["CLAUDE_CONFIG_DIR"], r"C:\keep\me")
        self.assertEqual(env["PATH"], "p")
        self.assertIn("LOCALAPPDATA", changed)

    def test_a_clean_environment_is_left_alone(self):
        env = {"LOCALAPPDATA": r"C:\Users\someone\AppData\Local", "PATH": "p"}
        self.assertEqual(studio_core.sanitize_inherited_env(env), [])
        self.assertEqual(env, {"LOCALAPPDATA": r"C:\Users\someone\AppData\Local", "PATH": "p"})


class UsageBackoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()         # an account listed here gets its number: never in the owner's settings
        self.addCleanup(tmp.cleanup)
        meta = mock.patch.object(studio_core, "STUDIO_META_FILE", Path(tmp.name) / "studio_meta.json")
        meta.start()
        self.addCleanup(meta.stop)
        studio_core._LAST_OAUTH_FETCH.clear()
        studio_core._OAUTH_BACKOFF.clear()
        studio_core._OAUTH_REFUSED.clear()
        studio_core._OAUTH_EMAIL.clear()
        self.addCleanup(studio_core._LAST_OAUTH_FETCH.clear)
        self.addCleanup(studio_core._OAUTH_BACKOFF.clear)
        self.addCleanup(studio_core._OAUTH_REFUSED.clear)
        self.addCleanup(studio_core._OAUTH_EMAIL.clear)

    def test_profile_is_asked_once_per_token_not_on_every_refresh(self):
        calls = []
        ok = {"five_hour": {"utilization": 10, "resets_at": ""}}

        def fake_get(url, token, timeout=10.0):
            calls.append(url)
            if url == studio_core._OAUTH_PROFILE_URL:
                return {"account": {"email": "a@x"}}, 200
            return ok, 200

        with mock.patch.object(studio_core, "read_oauth_token", return_value="tok"), \
             mock.patch.object(studio_core, "_oauth_get_json", side_effect=fake_get):
            first = studio_core.fetch_oauth_usage(Path("acct"), bypass_cooldown=True)
            second = studio_core.fetch_oauth_usage(Path("acct"), bypass_cooldown=True)
        self.assertEqual(first[1], "a@x")
        self.assertEqual(second[1], "a@x")
        self.assertEqual(calls.count(studio_core._OAUTH_PROFILE_URL), 1)
        self.assertEqual(calls.count(studio_core._OAUTH_USAGE_URL), 2)
        with mock.patch.object(studio_core, "read_oauth_token", return_value="new-token"), \
             mock.patch.object(studio_core, "_oauth_get_json", side_effect=fake_get):
            studio_core.fetch_oauth_usage(Path("acct"), bypass_cooldown=True)
        self.assertEqual(calls.count(studio_core._OAUTH_PROFILE_URL), 2)   # a new sign-in is named again

    def test_signed_out_account_is_not_asked_again_right_away(self):
        calls = []

        def fake_get(url, token, timeout=10.0):
            calls.append(url)
            return None, 401

        with mock.patch.object(studio_core, "read_oauth_token", return_value="tok"), \
             mock.patch.object(studio_core, "_oauth_get_json", side_effect=fake_get):
            first = studio_core.fetch_oauth_usage(Path("acct"))
            second = studio_core.fetch_oauth_usage(Path("acct"), bypass_cooldown=True)
        self.assertFalse(first[0])
        self.assertTrue(first[3])
        self.assertEqual(len(calls), 1)            # the usage endpoint is skipped after a 401 profile
        self.assertEqual(second[3], first[3])      # second call served from the backoff, no request

    def _forget_process_memory(self):          # what a new `cladx` process starts with
        studio_core._LAST_OAUTH_FETCH.clear()
        studio_core._OAUTH_BACKOFF.clear()
        studio_core._OAUTH_REFUSED.clear()
        studio_core._OAUTH_EMAIL.clear()

    def _shared(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(studio_core, "_SHARED_CACHE", Path(tmp.name) / "usage_shared.json")
        patch.start()
        self.addCleanup(patch.stop)
        return Path(tmp.name) / "usage_shared.json"

    def test_separate_processes_share_the_cooldown_and_never_store_the_token(self):
        shared = self._shared()
        calls = []
        ok = {"five_hour": {"utilization": 10, "resets_at": ""}}

        def fake_get(url, token, timeout=10.0):
            calls.append(url)
            return ({"account": {"email": "a@x"}}, 200) if url == studio_core._OAUTH_PROFILE_URL else (ok, 200)

        with (mock.patch.object(studio_core, "read_oauth_token", return_value="secret-token-value"),
              mock.patch.object(studio_core, "_oauth_get_json", side_effect=fake_get)):
            first = studio_core.fetch_oauth_usage(Path("acct"))
            self._forget_process_memory()
            second = studio_core.fetch_oauth_usage(Path("acct"))
            self._forget_process_memory()
            third = studio_core.fetch_oauth_usage(Path("acct"), bypass_cooldown=True)
        self.assertEqual(len(calls), 3)            # profile + usage, then one usage for the forced refresh
        self.assertEqual((second[0], second[1], second[2]), (first[0], first[1], first[2]))
        self.assertEqual(third[1], "a@x")          # the name is reused too: no second profile call
        self.assertNotIn("secret-token-value", shared.read_text(encoding="utf-8"))

    def test_a_signed_out_account_backs_off_across_processes(self):
        self._shared()
        calls = []
        def signed_out(*_a, **_k):
            calls.append(1)
            return None, 401

        with (mock.patch.object(studio_core, "read_oauth_token", return_value="tok"),
              mock.patch.object(studio_core, "_oauth_get_json", side_effect=signed_out)):
            studio_core.fetch_oauth_usage(Path("acct"))
            self._forget_process_memory()
            again = studio_core.fetch_oauth_usage(Path("acct"), bypass_cooldown=True)
        self.assertEqual(len(calls), 1)
        self.assertFalse(again[0])
        self.assertTrue(again[3])

    def _server(self, answers: dict) -> list:
        """A claude.ai that answers each token as `answers` says (a status, or the 5-hour percent used).
        Returns the list of tokens it was asked with; self.token is the one the profile holds."""
        asked: list = []

        def get(url, token, timeout=10.0):
            asked.append(token)
            answer = answers[token]
            if isinstance(answer, float):
                node = {"utilization": answer, "resets_at": ""}
                return ({"account": {"email": "a@x"}} if url == studio_core._OAUTH_PROFILE_URL
                        else {"five_hour": node, "seven_day": node}), 200
            return None, answer

        self.token, self.entry, self.clock = "old", None, 1000.0
        for patch in (mock.patch.object(studio_core, "read_oauth_token", side_effect=lambda _d: self.token),
                      mock.patch.object(studio_core, "_read_oauth_entry", side_effect=lambda _d: self.entry),
                      mock.patch.object(studio_core, "_oauth_get_json", side_effect=get),
                      mock.patch.object(studio_core.time, "monotonic", side_effect=lambda: self.clock)):
            patch.start()
            self.addCleanup(patch.stop)
        return asked

    def _snap(self, name: str, rows: list, issue: str = "") -> studio_core.AccountSnapshot:
        return studio_core.AccountSnapshot(key=name, display_name=name, is_main=False, profile_dir=None,
                                           userdata_dir=None, color_hex="#000000", signed_in=True, rows=rows,
                                           login_issue=issue)

    def test_a_refused_sign_in_stays_refused_and_never_shows_its_old_numbers(self):
        for shared in (False, True):
            with self.subTest(shared=shared):
                self._forget_process_memory()
                if shared:
                    self._shared()
                answers = {"old": 3.0}
                asked = self._server(answers)
                self.assertTrue(studio_core.fetch_oauth_usage(Path("acct"))[0])
                answers["old"] = 401
                self.clock += 600
                refused = studio_core.fetch_oauth_usage(Path("acct"))
                self.assertEqual((refused[0], refused[2]), (False, []))
                before = len(asked)
                for closed, wait in ((0.0, 60), (1800.0, 60), (1800.0, 1200)):   # open, just closed, later
                    self.clock += wait
                    if shared:
                        self._forget_process_memory()                            # each time a new `cladx`
                    again = studio_core.fetch_oauth_usage(Path("acct"), reuse_seconds=closed)
                    self.assertEqual((again[0], again[2], again[3]), (False, [], refused[3]))
                    self.assertTrue(studio_core.signin_refused(Path("acct")))
                self.assertEqual(len(asked), before)                             # the same token: no request
                self.clock += 1800
                answers["old"] = 0                                               # no network at the next try
                self.assertEqual(studio_core.fetch_oauth_usage(Path("acct"))[:3:2], (False, []))
                self.clock += 10
                self.assertEqual(studio_core.fetch_oauth_usage(Path("acct"))[:3:2], (False, []))

    def test_a_new_sign_in_is_read_at_once(self):
        for shared in (False, True):
            with self.subTest(shared=shared):
                self._forget_process_memory()
                if shared:
                    self._shared()
                asked = self._server({"old": 401, "new": 7.0})
                self.assertFalse(studio_core.fetch_oauth_usage(Path("acct"))[0])
                if shared:
                    self._forget_process_memory()
                self.token, self.clock = "new", self.clock + 60
                self.assertFalse(studio_core.signin_refused(Path("acct")))       # already before any request
                ok, _email, rows, err = studio_core.fetch_oauth_usage(Path("acct"))
                self.assertEqual((ok, rows[0][:2], err), (True, ("5h", 7.0), ""))
                self.assertEqual(asked, ["old", "new", "new"])
                self.token = "old"
                self.assertFalse(studio_core.signin_refused(Path("acct")))       # nothing left behind

    def test_a_token_that_only_ran_out_here_costs_no_request_and_is_not_signed_out(self):
        asked = self._server({"old": 3.0})
        soon, past = (time.time() + 3600) * 1000, (time.time() - 60) * 1000
        self.entry = {"expiresAt": past, "refreshExpiresAt": soon}
        ok, _email, rows, err = studio_core.fetch_oauth_usage(Path("acct"))
        self.assertEqual((ok, rows, asked), (False, [], []))
        self.assertTrue(err)
        self.assertFalse(studio_core.signin_refused(Path("acct")))
        self.entry = {"expiresAt": soon, "refreshExpiresAt": soon}
        self.assertTrue(studio_core.fetch_oauth_usage(Path("acct"))[0])           # opened: read right away
        count, self.clock = len(asked), self.clock + 7200
        self.entry = {"expiresAt": past, "refreshExpiresAt": soon}
        ok, _email, rows, err = studio_core.fetch_oauth_usage(Path("acct"))
        self.assertEqual((ok, rows[0][:2], err, len(asked)), (True, ("5h", 3.0), "", count))
        self.entry = {"expiresAt": past, "refreshExpiresAt": past}                # cannot be renewed any more
        self.assertEqual(studio_core.fetch_oauth_usage(Path("acct"))[:3:2], (False, []))
        self.assertTrue(studio_core.signin_refused(Path("acct")))
        self.assertEqual(len(asked), count)

    def test_an_account_whose_sign_in_was_refused_is_never_the_best(self):
        dead = self._snap("Dead", [("5h", 3.0, ""), ("7d", 5.0, "")], "Session expired")
        good = self._snap("Good", [("5h", 30.0, ""), ("7d", 30.0, "")])
        self.assertIs(studio_core.pick_best_account([dead, good]), good)
        self.assertIsNone(studio_core.pick_best_account([dead]))

    def test_a_stopped_session_never_goes_to_an_account_whose_sign_in_was_refused(self):
        import studio_features

        dead = self._snap("Dead", [], "Session expired")                 # its old numbers are not shown
        good = self._snap("Good", [("5h", 30.0, ""), ("7d", 30.0, "")])
        with mock.patch.object(studio_features, "project_account", return_value="Dead"):
            self.assertIs(studio_features.choose_relay_target([dead, good], "Work", "C:/p", ready=lambda _s: True), good)
            self.assertIsNone(studio_features.choose_relay_target([dead], "Work", "C:/p", ready=lambda _s: True))

    def _listing(self, root: Path, *, fetch: bool, cookies=None):
        with (mock.patch.object(studio_core, "map_running_profiles", return_value=({}, [], {})),
              mock.patch.object(studio_core, "find_profile_windows", return_value={}),
              mock.patch.object(engine, "default_slot_dir", return_value=root / "none"),
              mock.patch.object(engine, "list_profiles", return_value=[root]),
              mock.patch.object(engine, "claude_profile_userdata", side_effect=lambda p: p),
              mock.patch.object(studio_core, "detect_signed_in_hint", return_value=True),
              mock.patch.object(studio_core.usage, "fetch_all", side_effect=lambda t, _a: [cookies] * len(t))):
            return studio_core.list_account_snapshots(fetch_usage=fetch, use_disk_cache=False)[1]

    def test_the_card_offers_sign_in_when_the_session_was_refused_in_every_language(self):
        import i18n
        import studio_quick

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for lang in ("ar", "en", "fr"):
            with self.subTest(lang=lang), mock.patch.object(i18n, "_lang", lang):
                self._forget_process_memory()
                self._server({"old": 401})
                read = self._listing(Path(tmp.name), fetch=True)
                polled = self._listing(Path(tmp.name), fetch=False)              # the local poll keeps it
                for snap in (read, polled):
                    self.assertTrue(studio_quick.auth_expired(snap))
                    self.assertEqual(studio_quick._hint(snap), (studio_quick.usage_error_text("", True), True))
                self.assertFalse(polled.login_renewed)
                self.token = "new"
                polled = self._listing(Path(tmp.name), fetch=False)
                self.assertEqual((studio_quick.auth_expired(polled), polled.login_renewed), (False, True))

    def test_the_cookie_read_says_when_it_needs_a_sign_in_too(self):
        import studio_quick

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self._server({})
        self.token = None
        for code, expected in ((401, True), (403, False), (429, False)):
            res = studio_core.usage.ProfileUsage("Work")
            studio_core.usage._set_usage_error(res, studio_core.urllib.error.HTTPError("u", code, "", {}, None))
            snap = self._listing(Path(tmp.name), fetch=True, cookies=res)
            self.assertTrue(snap.usage_error)
            self.assertEqual(studio_quick.auth_expired(snap), expected, code)

    def test_the_local_poll_keeps_the_sign_in_button(self):
        import studio_quick
        import studio_ui

        win = mock.MagicMock()
        win._last_usage = {}
        win.isVisible.return_value = win.floating.isVisible.return_value = False
        read = self._snap("Work", [], "Session expired")
        read.usage_error = "session expired or invalid"
        studio_ui.StudioWindow._on_refresh_done(win, [read], True)
        polled = self._snap("Work", [])
        studio_ui.StudioWindow._on_refresh_done(win, [polled], False)
        self.assertTrue(studio_quick.auth_expired(polled))
        win.refresh_accounts.assert_not_called()
        renewed = self._snap("Work", [])                          # signed in again: read now, not at the
        renewed.login_renewed = True                              # next round, and the button goes
        studio_ui.StudioWindow._on_refresh_done(win, [renewed], False)
        self.assertFalse(studio_quick.auth_expired(renewed))
        win.refresh_accounts.assert_called_once_with(fetch_usage=True)

    def test_a_new_sign_in_another_process_has_read_is_not_asked_again(self):
        self._shared()
        asked = self._server({"old": 401, "new": 7.0})
        studio_core.fetch_oauth_usage(Path("acct"))
        memory = [dict(m) for m in (studio_core._OAUTH_REFUSED, studio_core._OAUTH_BACKOFF)]
        self.token = "new"
        self._forget_process_memory()                             # `cladx` reads it first
        self.assertTrue(studio_core.fetch_oauth_usage(Path("acct"))[0])
        count = len(asked)
        self._forget_process_memory()                             # and the studio, which saw the refusal, next
        studio_core._OAUTH_REFUSED.update(memory[0])
        studio_core._OAUTH_BACKOFF.update(memory[1])
        ok, _email, rows, _err = studio_core.fetch_oauth_usage(Path("acct"))
        self.assertEqual((ok, rows[0][:2], len(asked)), (True, ("5h", 7.0), count))

    def test_an_account_that_never_signed_in_is_not_told_its_sign_in_ended(self):
        import studio_quick

        new = self._snap("New", [], "Signed out")
        new.usage_error = "not signed in"
        self.assertEqual(studio_quick._hint(new)[0], studio_quick.tr('سجّل الدخول في هذا الحساب لعرض الاستهلاك'))

    def test_failures_back_off_longer_each_time_and_success_clears_it(self):
        with mock.patch.object(studio_core.time, "monotonic", return_value=1000.0):
            studio_core._note_failure("k", "", "e")
            first = studio_core._OAUTH_BACKOFF["k"][0]
            studio_core._note_failure("k", "", "e")
            second = studio_core._OAUTH_BACKOFF["k"][0]
        self.assertEqual(first, 1000.0 + 180.0)
        self.assertEqual(second, 1000.0 + 360.0)
        ok = {"five_hour": {"utilization": 10, "resets_at": ""}}
        with mock.patch.object(studio_core, "read_oauth_token", return_value="tok"), \
             mock.patch.object(studio_core, "_oauth_get_json", side_effect=[({}, 200), (ok, 200)]), \
             mock.patch.object(studio_core.time, "monotonic", return_value=5000.0):
            res = studio_core.fetch_oauth_usage(Path("k"))
        self.assertTrue(res[0])
        self.assertNotIn("k", studio_core._OAUTH_BACKOFF)


class RelayDistillTests(unittest.TestCase):
    SUMMARY = "\n".join([
        "1. Primary Request and Intent:", "   build the thing",
        "2. Key Technical Concepts:", "   " + "concept " * 300,
        "3. Files and Code Sections:", "   " + "code " * 2000,
        "4. Errors and fixes:", "   " + "error " * 400,
        "7. Pending Tasks:", "   PENDING_MARK",
        "8. Current Work:", "   CURRENT_MARK",
        "9. Optional Next Step:", "   NEXT_MARK",
    ])

    def test_long_summary_keeps_its_ending(self):
        out = studio_core._trim_compact_summary(self.SUMMARY, 6000)
        self.assertLessEqual(len(out), 6000)
        for mark in ("build the thing", "PENDING_MARK", "CURRENT_MARK", "NEXT_MARK"):
            self.assertIn(mark, out)
        self.assertIn("[trimmed]", out)
        self.assertEqual(studio_core._trim_compact_summary("short", 6000), "short")

    def test_limit_notices_and_edits_are_handled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.jsonl"
            recs = [
                {"type": "user", "message": {"role": "user", "content": "please fix the bug"}},
                {"type": "assistant", "message": {"model": "claude-opus-5-5", "content": [
                    {"type": "text", "text": "Fixing it now in the core module, then running the tests."},
                    {"type": "tool_use", "name": "Edit", "input": {"file_path": "C:/p/core.py"}},
                ]}},
                {"type": "assistant", "message": {"model": "claude-opus-5-5", "content": [
                    {"type": "text", "text": "Done: the bug is fixed and all tests pass."}]}},
                {"type": "assistant", "isApiErrorMessage": True, "error": "rate_limit", "message": {
                    "model": "<synthetic>", "content": [{"type": "text", "text": "You've hit your 5-hour limit"}]}},
            ]
            path.write_text("\n".join(json.dumps(r) for r in recs), encoding="utf-8")
            out = studio_core.extract_distilled_transcript(path)
        self.assertEqual(out["final_assistant_text"], "Done: the bug is fixed and all tests pass.")
        self.assertNotIn("5-hour limit", out["seed_user_text"])
        self.assertIn("C:/p/core.py", out["seed_user_text"])


class LoginExpiryTests(unittest.TestCase):
    def test_the_earlier_of_token_and_cookie_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            ud = Path(tmp)
            (ud / "Network").mkdir()
            (ud / "config.json").write_text("{}", encoding="utf-8")
            cookie_unix = 1_800_000_000
            con = sqlite3.connect(str(ud / "Network" / "Cookies"))
            con.execute("CREATE TABLE cookies (host_key TEXT, name TEXT, expires_utc INTEGER, encrypted_value BLOB)")
            con.execute("INSERT INTO cookies VALUES ('.claude.ai', 'sessionKey', ?, x'00')",
                        ((cookie_unix + 11_644_473_600) * 1_000_000,))
            con.execute("INSERT INTO cookies VALUES ('.claude.ai', 'other', 1, x'00')")
            con.commit()
            con.close()
            studio_core._LOGIN_CACHE.clear()
            with mock.patch.object(studio_core, "_read_oauth_entry",
                                   return_value={"token": "t", "refreshExpiresAt": (cookie_unix + 5000) * 1000}):
                self.assertAlmostEqual(studio_core.login_expiry(ud), cookie_unix, delta=1)
            studio_core._LOGIN_CACHE.clear()
            with mock.patch.object(studio_core, "_read_oauth_entry",
                                   return_value={"token": "t", "refreshExpiresAt": (cookie_unix - 5000) * 1000}):
                self.assertAlmostEqual(studio_core.login_expiry(ud), cookie_unix - 5000, delta=1)
            studio_core._LOGIN_CACHE.clear()
        self.assertEqual(studio_core.login_expiry(None), 0.0)

    def test_status_text_warns_under_ten_days(self):
        import studio_quick
        now = 1_000_000.0
        self.assertEqual(studio_quick.login_status(0), ("", False))
        self.assertFalse(studio_quick.login_status(now + 20 * 86400, now)[1])
        self.assertTrue(studio_quick.login_status(now + 5 * 86400, now)[1])
        self.assertTrue(studio_quick.login_status(now - 1, now)[1])


class SubscriptionDateTests(unittest.TestCase):
    """When each plan renews or stops: claude.ai's billing answer, the owner's own date, the card text."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.ud = self.root / "ud"
        self.ud.mkdir()
        p = mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "studio_meta.json")
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.temp_dir.cleanup)

    def _snap(self, key="acc1", **kw) -> studio_core.AccountSnapshot:
        base = dict(key=key, display_name=key, is_main=False, profile_dir=self.ud, userdata_dir=self.ud,
                    color_hex="#fff", signed_in=True)
        base.update(kw)
        return studio_core.AccountSnapshot(**base)

    def test_parse_renewal_cancellation_and_trial(self):
        renew = usage.parse_subscription({"status": "active", "next_charge_date": "2026-12-20",
                                          "payment_method": {"brand": "visa"}})
        self.assertTrue(renew["renews"])
        self.assertEqual(datetime.date.fromtimestamp(renew["ends"]), datetime.date(2026, 12, 20))
        stop = usage.parse_subscription({"status": "active", "next_charge_at": "2026-12-20T10:00:00Z",
                                         "plan_ending_at": "2026-12-18T10:00:00Z"})
        self.assertFalse(stop["renews"])               # a cancelled plan: its end wins over the next charge
        self.assertEqual(stop["ends"], datetime.datetime(2026, 12, 18, 10, tzinfo=datetime.timezone.utc).timestamp())
        trial = usage.parse_subscription({"status": "trialing", "next_charge_date": "2026-12-09", "payment_method": None})
        self.assertFalse(trial["renews"])              # no card: the trial just stops
        self.assertEqual(usage.parse_subscription({"status": "active"}), {"status": "active", "ends": 0.0, "renews": False})
        self.assertEqual(usage.parse_subscription(None)["ends"], 0.0)
        self.assertEqual(usage.parse_subscription({"next_charge_date": "soon"})["ends"], 0.0)

    def test_refresh_saves_dates_and_waits_before_asking_again(self):
        now = time.time()
        calls = []

        def fake(ud):
            calls.append(ud)
            return {"status": "active", "ends": now + 10 * 86400, "renews": True}, ""

        snaps = [self._snap(), self._snap("out", signed_in=False)]
        self.assertEqual(studio_core.refresh_subscriptions(snaps, now=now, fetch=fake), 1)
        self.assertEqual(len(calls), 1)                 # the signed-out account is never asked
        self.assertTrue(snaps[0].sub_renews)
        self.assertAlmostEqual(snaps[0].sub_ends, now + 10 * 86400)
        self.assertEqual(studio_core.refresh_subscriptions(snaps, now=now + 3600, fetch=fake), 0)
        fresh = [self._snap()]
        studio_core._apply_saved_labels(fresh)          # shown from disk before any new request
        self.assertAlmostEqual(fresh[0].sub_ends, now + 10 * 86400)
        self.assertEqual(studio_core.refresh_subscriptions(snaps, now=now + 13 * 3600, fetch=fake), 1)

    def test_a_failed_read_keeps_the_last_date(self):
        now = time.time()
        snaps = [self._snap()]
        studio_core.refresh_subscriptions(snaps, now=now, fetch=lambda ud: ({"status": "active", "ends": now + 86400 * 4,
                                                                          "renews": False}, ""))
        asked = studio_core.refresh_subscriptions(snaps, now=now + 13 * 3600, fetch=lambda ud: (None, "HTTP 500"))
        self.assertEqual(asked, 1)
        self.assertAlmostEqual(snaps[0].sub_ends, now + 86400 * 4)
        # a server error waits hours; a locked store (Claude open) is local and looks again soon
        self.assertEqual(studio_core.refresh_subscriptions(snaps, now=now + 14 * 3600, fetch=lambda ud: (None, "x")), 0)
        studio_core.refresh_subscriptions(snaps, now=now + 17 * 3600, fetch=lambda ud: (None, "locked"))
        self.assertEqual(studio_core.refresh_subscriptions(snaps, now=now + 17 * 3600 + 700,
                                                           fetch=lambda ud: (None, "locked")), 1)

    def test_owner_date_wins_and_can_be_cleared(self):
        now = time.time()
        snaps = [self._snap()]
        studio_core.refresh_subscriptions(snaps, now=now, fetch=lambda ud: ({"status": "active", "ends": now + 20 * 86400,
                                                                          "renews": True}, ""))
        with self.assertRaises(ValueError):
            studio_core.set_subscription_end("acc1", "31/12/2026")
        studio_core.set_subscription_end("acc1", "2027-01-05")
        studio_core._apply_saved_labels(snaps)
        self.assertTrue(snaps[0].sub_manual)
        self.assertFalse(snaps[0].sub_renews)
        self.assertEqual(datetime.date.fromtimestamp(snaps[0].sub_ends), datetime.date(2027, 1, 5))
        self.assertEqual(studio_core.get_subscription_end("acc1"), "2027-01-05")
        studio_core.set_subscription_end("acc1", "")
        studio_core._apply_saved_labels(snaps)
        self.assertFalse(snaps[0].sub_manual)
        self.assertTrue(snaps[0].sub_renews)

    def test_a_renewal_that_never_came_is_an_ended_plan(self):
        now = time.time()
        meta = {"subs": {"acc1": {"status": "active", "ends": now + 20 * 86400, "renews": True, "at": now - 86400}},
                "sub_status": {"acc1": "canceled"}}
        snap = self._snap(plan="Free")
        studio_core._apply_subscriptions([snap], meta)
        self.assertFalse(snap.sub_renews)
        self.assertEqual(studio_core.plan_inactive(snap, now), "ended")
        still = self._snap(plan="Pro")                   # cancelled but paid, or paid again: the date stands
        studio_core._apply_subscriptions([still], meta)
        self.assertTrue(still.sub_renews)
        self.assertAlmostEqual(still.sub_ends, now + 20 * 86400)

    def test_card_text(self):
        import studio_quick
        now = datetime.datetime(2026, 12, 5, 12).timestamp()
        day = 86400
        at = now + 3.5 * 3600
        text = lambda **kw: studio_quick.subscription_status(self._snap(**kw), now)
        clock = mock.patch("PySide6.QtCore.QLocale.timeFormat", return_value="h:mm AP")
        clock.start()
        self.addCleanup(clock.stop)
        self.assertEqual(text(), ("", False))
        renews, warn = text(sub_ends=at + 12 * day, sub_renews=True, sub_status="active")
        self.assertEqual(renews, "الاشتراك يتجدد: الخميس 2026/12/17، 3:30 م (بعد 12 ي 3 س)")
        self.assertFalse(warn)                          # a plan that renews never warns
        self.assertEqual(text(sub_ends=at + 3 * day, sub_status="active"),
                         ("الاشتراك ينتهي: الثلاثاء 2026/12/08، 3:30 م (بعد 3 ي 3 س)", True))
        self.assertFalse(text(sub_ends=at + 9 * day)[1])
        self.assertEqual(text(sub_ends=at + day, sub_status="trialing")[0], "التجربة تنتهي: غداً 3:30 م (بعد 1 ي 3 س)")
        self.assertEqual(text(sub_ends=at), ("الاشتراك ينتهي: اليوم 3:30 م (بعد 3 س)", True))
        self.assertEqual(text(sub_ends=now + 1500), ("الاشتراك ينتهي: اليوم 12:25 م (بعد 25 د)", True))
        # only the day is known (the owner's own date, or a bare calendar date): no hour is made up
        self.assertEqual(text(sub_ends=at + 3 * day, sub_manual=True)[0], "الاشتراك ينتهي: الثلاثاء 2026/12/08")
        self.assertEqual(text(sub_ends=now + 3 * day)[0], "الاشتراك ينتهي: الثلاثاء 2026/12/08")
        self.assertEqual(text(sub_ends=now - day), ("انتهى الاشتراك", True))
        trial = dict(sub_renews=True, sub_status="trialing")   # a charge is named: it still ends first
        said, warn = text(sub_ends=at + 2 * day, **trial)
        self.assertTrue(said.startswith("التجربة تنتهي: الإثنين 2026/12/07، 3:30 م"))
        self.assertIn("إن لم ينجح الدفع", said)
        self.assertTrue(warn)
        self.assertEqual(text(sub_ends=now - 60, **trial), ("انتهت التجربة", True))
        count = lambda **kw: studio_quick.subscription_countdown(self._snap(**kw), now)
        self.assertEqual(count(sub_ends=at, **trial), ("3 س", "ينتهي 3:30 م", True))
        self.assertEqual(count(sub_ends=at + 2 * day, **trial), ("2", "يوم للتجربة", True))
        self.assertEqual(count(sub_ends=at, sub_renews=True, sub_status="active"), ("3 س", "يتجدد 3:30 م", False))
        self.assertEqual(count(sub_ends=now - 60, **trial), ("انتهى", "التجربة", True))
        self.assertEqual(text(sub_status="past_due"), ("الدفع متأخر — الاشتراك معلّق", True))


class GracefulCloseTests(unittest.TestCase):
    def test_close_asks_first_and_forces_only_what_is_left(self):
        alive = {11: True, 12: True}
        posted, killed = [], []

        def fake_post(hwnd, msg, w, l):
            posted.append((hwnd, msg))
            alive[11] = False                       # the main process exits on WM_CLOSE

        with mock.patch.object(studio_core, "_account_pids", return_value=[11, 12]), \
             mock.patch.object(studio_core, "end_session_close", return_value=False), \
             mock.patch.object(studio_core, "find_profile_windows", return_value={"Work": [501]}), \
             mock.patch.object(studio_core._USER32, "PostMessageW", side_effect=fake_post), \
             mock.patch.object(studio_core, "_pid_alive", side_effect=lambda p: alive[p]), \
             mock.patch.object(studio_core.engine, "_kill_pids", side_effect=lambda p: killed.extend(p)), \
             mock.patch.object(studio_core.time, "sleep"):
            n = studio_core.close_account("Work", grace=0.0)
        self.assertEqual(posted, [(501, 0x0010)])
        self.assertEqual(killed, [12])
        self.assertEqual(n, 2)

    def test_force_close_waits_for_the_sign_in_to_be_saved(self):
        order = []
        with mock.patch.object(studio_core, "_account_pids", return_value=[12]), \
             mock.patch.object(studio_core, "end_session_close", return_value=False), \
             mock.patch.object(studio_core, "find_profile_windows", return_value={}), \
             mock.patch.object(studio_core, "_pid_alive", return_value=True), \
             mock.patch.object(studio_core, "_account_userdata_dir", return_value=Path("ud")), \
             mock.patch.object(studio_core, "_wait_until_sign_in_saved",
                               side_effect=lambda d: order.append(("wait", d))), \
             mock.patch.object(studio_core.engine, "_kill_pids", side_effect=lambda p: order.append(("kill", p))), \
             mock.patch.object(studio_core.time, "sleep"):
            studio_core.close_account("Work", grace=0.0)
        self.assertEqual(order, [("wait", Path("ud")), ("kill", [12])])

    def test_sign_in_files_must_be_still_before_a_force_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            ud = Path(tmp)
            (ud / "Network").mkdir()
            cfg = ud / "config.json"
            cfg.write_text("{}", encoding="utf-8")
            old = time.time() - 60
            os.utime(cfg, (old, old))
            self.assertTrue(studio_core._wait_until_sign_in_saved(ud, limit=0.0))
            cfg.write_text("{}", encoding="utf-8")                 # just written: not safe yet
            self.assertFalse(studio_core._wait_until_sign_in_saved(ud, limit=0.0))
            os.utime(cfg, (old, old))
            (ud / "Network" / "Cookies-journal").write_bytes(b"")  # a cookie write is open
            self.assertFalse(studio_core._wait_until_sign_in_saved(ud, limit=0.0))

    def test_claude_asked_to_quit_like_at_sign_out_is_never_forced(self):
        with mock.patch.object(studio_core, "_account_pids", return_value=[11, 12]), \
             mock.patch.object(studio_core, "end_session_close", return_value=True) as ask, \
             mock.patch.object(studio_core._USER32, "PostMessageW") as post, \
             mock.patch.object(studio_core.engine, "_kill_pids") as kill:
            self.assertEqual(studio_core.close_account("Work"), 2)
        ask.assert_called_once_with([11, 12])
        post.assert_not_called()
        kill.assert_not_called()

    def test_the_sign_out_request_goes_to_every_window_then_waits_for_the_quit(self):
        alive = {11: True, 12: True}
        sent = []

        def send(hwnd, msg, wparam, lparam, timeout_ms):
            sent.append((hwnd, msg, wparam, lparam))
            if msg == studio_core._WM_ENDSESSION:
                alive[11] = alive[12] = False           # it saves and quits on the second message

        with mock.patch.object(studio_core, "_windows_of_pids", return_value=[501, 502]), \
             mock.patch.object(studio_core, "_send_message", side_effect=send), \
             mock.patch.object(studio_core, "_pid_alive", side_effect=lambda p: alive[p]):
            self.assertTrue(studio_core.end_session_close([11, 12]))
        q, e, close = studio_core._WM_QUERYENDSESSION, studio_core._WM_ENDSESSION, studio_core._ENDSESSION_CLOSEAPP
        self.assertEqual(sent, [(501, q, 0, close), (502, q, 0, close), (501, e, 1, close), (502, e, 1, close)])

    def test_a_claude_that_ignores_the_request_is_reported_so_the_old_way_runs(self):
        with mock.patch.object(studio_core, "_windows_of_pids", return_value=[501]), \
             mock.patch.object(studio_core, "_send_message"), \
             mock.patch.object(studio_core, "_pid_alive", return_value=True):
            self.assertFalse(studio_core.end_session_close([11], wait=0.0))

    def test_nothing_running_does_nothing(self):
        with mock.patch.object(studio_core, "_account_pids", return_value=[]), \
             mock.patch.object(studio_core.engine, "_kill_pids") as kill:
            self.assertEqual(studio_core.close_account("Work"), 0)
        kill.assert_not_called()


class UsageHistoryTests(unittest.TestCase):
    def test_daily_use_follows_the_weekly_percentage(self):
        import usage_history
        from datetime import datetime

        day1 = datetime(2026, 12, 1, 10).timestamp()
        day2 = datetime(2026, 12, 2, 10).timestamp()
        data: dict = {}
        usage_history.update(data, "Work", [("5h", 20.0, ""), ("7d", 10.0, "")], day1)   # first reading: baseline
        usage_history.update(data, "Work", [("5h", 55.0, ""), ("7d", 14.5, "")], day1 + 3600)
        usage_history.update(data, "Work", [("5h", 5.0, ""), ("7d", 18.0, "")], day2)
        usage_history.update(data, "Work", [("5h", 9.0, ""), ("7d", 3.0, "")], day2 + 60)  # weekly reset
        days = data["Work"]["days"]
        self.assertAlmostEqual(days["2026-12-01"]["used"], 4.5)
        self.assertEqual(days["2026-12-01"]["peak5"], 55.0)
        self.assertAlmostEqual(days["2026-12-02"]["used"], 3.5 + 3.0)
        series = usage_history.daily_series(data, "Work", 3, today=datetime(2026, 12, 3).date())
        self.assertEqual([round(u, 1) for _, u, _ in series], [4.5, 6.5, 0.0])
        self.assertEqual(usage_history.daily_series({}, "None", 2)[0][1], 0.0)

    def test_old_days_are_pruned(self):
        import usage_history
        from datetime import datetime, timedelta

        now = datetime(2026, 12, 4, 12)
        data = {"Work": {"days": {(now - timedelta(days=200)).date().isoformat(): {"used": 1, "peak5": 1}}}}
        usage_history.update(data, "Work", [("7d", 1.0, "")], now.timestamp())
        self.assertEqual(list(data["Work"]["days"]), ["2026-12-04"])


class GlobalHotkeyTests(unittest.TestCase):
    def test_bindings_are_unique_and_avoid_claude_quick_entry(self):
        import global_hotkeys

        keys = [vk for _, vk, _ in global_hotkeys.BINDINGS]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertNotIn(0x20, keys)            # Ctrl+Alt+Space belongs to Claude's quick entry
        self.assertEqual(global_hotkeys.BINDINGS[0][0], 0)


class EditedRelayTests(unittest.TestCase):
    def test_the_reviewed_summary_is_what_the_new_session_starts_from(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src_jsonl = tmp / "proj" / "src.jsonl"
            src_jsonl.parent.mkdir()
            src_jsonl.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}), encoding="utf-8")
            src_meta = tmp / "local_src.json"
            src_meta.write_text(json.dumps({"title": "Fix", "cliSessionId": "cli-1"}), encoding="utf-8")
            dest = tmp / "dest"
            dest.mkdir()
            sess = studio_core.CodeSessionEntry(
                source_key="__main__", source_name="Main", account_uuid="a", org_uuid="o",
                filename="local_src.json", file_path=src_meta, cli_session_id="cli-1", title="Fix", cwd="C:/p",
                last_activity="", raw_tokens=90000)
            distilled = studio_core.extract_distilled_transcript(src_jsonl)
            distilled["seed_user_text"] = "EDITED SUMMARY"
            with mock.patch.object(studio_core, "_resolve_target_session_dir", return_value=("acct", "org", dest)),                  mock.patch.object(studio_core, "inspect_cli_session_metrics", return_value=(1, 90000, src_jsonl)),                  mock.patch.object(studio_core, "load_studio_meta", return_value={}),                  mock.patch.object(studio_core, "_mutate_studio_meta"):
                res = studio_core.compact_relay_code_session(sess, "Work", distilled=distilled)
            self.assertEqual(res["status"], "copied")
            written = Path(res["cli_jsonl"]).read_text(encoding="utf-8")
            self.assertIn("EDITED SUMMARY", written)
            self.assertEqual(res["distilled_est_tokens"], studio_core.estimate_relay_tokens("EDITED SUMMARY",
                             distilled["final_assistant_text"]))


class LocaleTests(unittest.TestCase):
    def test_every_translation_keeps_placeholders_and_line_breaks(self):
        import re

        ph = re.compile(r"\{\d+(?::[^}]*)?\}")
        english = set(i18n.EN.values())
        for path in sorted(i18n.LOCALE_DIR.glob("[a-z]*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn(path.stem, i18n.LANGS, path.name)
            for key, value in data.items():
                self.assertIn(key, english, f"{path.name}: unknown key {key!r}")
                self.assertEqual(sorted(ph.findall(key)), sorted(ph.findall(value)), f"{path.name}: {key!r}")
                self.assertEqual(key.count("\n"), value.count("\n"), f"{path.name}: {key!r}")

    def test_missing_translation_falls_back_to_english(self):
        try:
            i18n.set_language("de", persist=False)
            self.assertEqual(i18n.tr("مفتوح • {0} نوافذ", 3), "Offen • 3 Fenster")
            with mock.patch.dict(i18n._catalogs, {"de": {}}):
                self.assertEqual(i18n.tr("مفتوح"), "Open")
            self.assertFalse(i18n.is_rtl())
        finally:
            i18n.set_language("ar", persist=False)

    def test_new_installs_follow_windows_or_english(self):
        with mock.patch("PySide6.QtCore.QLocale.uiLanguages", return_value=["ja-JP", "en-US"]):
            self.assertEqual(i18n.system_language(), "ja")
        with mock.patch("PySide6.QtCore.QLocale.uiLanguages", return_value=["sv-SE"]):
            self.assertEqual(i18n.system_language(), "en")


class LimitWatchTests(unittest.TestCase):
    def _notice(self, **extra):
        rec = {"type": "assistant", "isApiErrorMessage": True,
               "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "You've hit your 5-hour limit"}]}}
        rec.update(extra)
        return rec

    def test_only_real_quota_stops_count(self):
        import limit_watch

        self.assertTrue(limit_watch._is_limit_notice(self._notice(error="rate_limit")))
        self.assertTrue(limit_watch._is_limit_notice(self._notice()))
        self.assertFalse(limit_watch._is_limit_notice(self._notice(error="authentication_failed")))
        self.assertFalse(limit_watch._is_limit_notice({"type": "assistant", "message": {"model": "claude-opus-5-5",
                                                       "content": "the rate limit is fine"}}))

    def test_scan_reports_each_stop_once(self):
        import limit_watch

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            proj.mkdir()
            (proj / "abc.jsonl").write_text(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n"
                                           + json.dumps(self._notice(error="rate_limit")) + "\n", encoding="utf-8")
            (proj / "ok.jsonl").write_text(json.dumps({"type": "assistant", "message": {"content": "done"}}), encoding="utf-8")
            seen: set = set()
            self.assertEqual(limit_watch.scan(seen, root=Path(tmp)), ["abc"])
            self.assertEqual(limit_watch.scan(seen, root=Path(tmp)), [])
            self.assertEqual(limit_watch.scan(set(), now=time.time() + 3600, root=Path(tmp)), [])   # too old

    def test_stops_from_before_the_app_opened_stay_quiet(self):
        import limit_watch

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            proj.mkdir()
            (proj / "old.jsonl").write_text(json.dumps(self._notice(error="rate_limit")) + "\n", encoding="utf-8")
            seen: set = set()
            limit_watch.prime(seen, root=Path(tmp))
            self.assertIn(limit_watch.PRIMED, seen)
            self.assertEqual(limit_watch.scan(seen, root=Path(tmp)), [])            # already there: no notice
            (proj / "new.jsonl").write_text(json.dumps(self._notice(error="rate_limit")) + "\n", encoding="utf-8")
            self.assertEqual(limit_watch.scan(seen, root=Path(tmp)), ["new"])       # a stop after opening: told

    def test_a_stop_is_told_once_even_when_the_file_changes_or_is_copied(self):
        import limit_watch

        now = time.time()
        stamp = datetime.datetime.fromtimestamp(now - 60, datetime.timezone.utc).isoformat().replace("+00:00", "Z")
        stop = json.dumps(self._notice(error="rate_limit", uuid="u-1", timestamp=stamp)) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            proj.mkdir()
            f = proj / "abc.jsonl"
            f.write_text(stop, encoding="utf-8")
            seen: set = set()
            self.assertEqual(limit_watch.scan(seen, now=now, root=Path(tmp)), ["abc"])
            # Claude writes another (non-message) record later: the file time moves, the stop is the same
            with f.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"type": "system", "subtype": "stop_hook"}) + "\n")
            os.utime(f, (now + 5, now + 5))
            self.assertEqual(limit_watch.scan(seen, now=now + 5, root=Path(tmp)), [])
            # a fork copies the transcript, stop included
            (proj / "fork.jsonl").write_text(stop, encoding="utf-8")
            self.assertEqual(limit_watch.scan(seen, now=now + 6, root=Path(tmp)), [])

    def test_an_old_stop_touched_later_stays_quiet(self):
        import limit_watch

        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=11)).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            proj.mkdir()
            (proj / "late.jsonl").write_text(
                json.dumps(self._notice(error="rate_limit", uuid="u-2", timestamp=old)) + "\n", encoding="utf-8")
            seen: set = {limit_watch.PRIMED}
            self.assertEqual(limit_watch.scan(seen, root=Path(tmp)), [])


class UpdateTests(unittest.TestCase):
    def test_version_compare(self):
        import updates

        self.assertTrue(updates.is_newer("v1.2.0", "1.0.0"))
        self.assertFalse(updates.is_newer("v1.0.0", "1.0.0"))
        self.assertFalse(updates.is_newer("0.9", "1.0.0"))
        with mock.patch.object(updates, "UPDATE_REPO", ""):
            self.assertFalse(updates.check_due(0))
            self.assertIsNone(updates.latest_release())


class RichRelayTests(unittest.TestCase):
    def _write(self, tmp, recs):
        path = Path(tmp) / "s.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in recs), encoding="utf-8")
        return path

    def test_uncompacted_session_keeps_first_request_and_task_list(self):
        recs = [{"type": "user", "message": {"role": "user", "content": f"request number {i} " + "x" * 300}} for i in range(60)]
        recs.append({"type": "assistant", "message": {"model": "m", "content": [
            {"type": "text", "text": "Working through the list now, step by step as planned."},
            {"type": "tool_use", "name": "TodoWrite", "input": {"todos": [
                {"content": "Build the API", "status": "completed"},
                {"content": "Write the tests", "status": "in_progress"},
                {"content": "Ship it", "status": "pending"}]}}]}})
        recs.append({"type": "assistant", "message": {"model": "m", "content": [{"type": "text", "text": "Tests half done."}]}})
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, recs)
            light = studio_core.extract_distilled_transcript(path, detail="light")
            full = studio_core.extract_distilled_transcript(path, detail="full")
        seed = light["seed_user_text"]
        self.assertIn("request number 0 ", seed)             # the original intent survives the budget
        self.assertIn("request number 59 ", seed)
        self.assertIn("earlier requests omitted", seed)
        self.assertIn("- [x] Build the API", seed)
        self.assertIn("- [>] Write the tests", seed)
        self.assertIn("- [ ] Ship it", seed)
        self.assertIn("## How to resume", seed)
        self.assertFalse(light["has_compact_summary"])
        self.assertGreater(full["distilled_est_tokens"], light["distilled_est_tokens"])
        self.assertEqual(full["user_turns"], 60)

    def test_history_and_undo_remove_only_the_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "local_copy.json"
            copy.write_text("{}", encoding="utf-8")
            original = Path(tmp) / "local_original.json"
            original.write_text("{}", encoding="utf-8")
            meta = {"relay_log": [{"title": "T", "ts": 5.0, "mode": "raw", "dest_file": str(copy)}]}

            def mutate(fn):
                fn(meta)
                return meta

            with mock.patch.object(studio_core, "load_studio_meta", return_value=meta), \
                 mock.patch.object(studio_core, "_mutate_studio_meta", side_effect=mutate):
                hist = studio_core.relay_history()
                self.assertTrue(hist[0]["exists"])
                self.assertTrue(studio_core.undo_relay(hist[0]))
            self.assertFalse(copy.exists())
            self.assertTrue(original.exists())
            self.assertEqual(meta["relay_log"], [])


if __name__ == "__main__":
    unittest.main()
