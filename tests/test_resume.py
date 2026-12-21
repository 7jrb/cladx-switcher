# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Continuing a session in another account through Claude Desktop's own resume link."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import engine
import i18n
import studio_core

i18n.set_language("ar", persist=False)   # the expected strings are the Arabic source text

CLI = "0468944c-a67b-4bd7-8a2e-34a82f4bafeb"
OTHER = "8c1eee47-0bc1-4c30-87ce-fe53ca0545e4"


class ResumeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.running = self.root / "sessions"
        self.running.mkdir()
        self.main_dir = self.root / "MainSlot"
        for p in (
            mock.patch.object(engine, "PROJECT_DIR", self.root),
            mock.patch.object(engine, "PROFILES_DIR", self.root / engine.CLAUDE.profiles_dirname),
            mock.patch.object(engine, "default_slot_dir", return_value=self.main_dir),
            mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "data" / "studio_meta.json"),
            mock.patch.object(studio_core, "_RUNNING_DIR", self.running),
        ):
            p.start()
            self.addCleanup(p.stop)

    def _exe(self, key: str) -> str:
        base = self.main_dir if key == studio_core.MAIN_KEY else self.root / engine.CLAUDE.profiles_dirname / key
        return str(base / "claude-code" / "2.1.335" / "abc" / "claude.exe")

    def _register(self, pid: int, cli: str, status: str) -> None:
        (self.running / f"{pid}.json").write_text(
            json.dumps({"pid": pid, "sessionId": cli, "status": status, "kind": "interactive"}), encoding="utf-8")

    def _session(self, source: str = "Work") -> studio_core.CodeSessionEntry:
        return studio_core.CodeSessionEntry(
            source_key=source, source_name=source, account_uuid="a", org_uuid="o", filename="local_x.json",
            file_path=self.root / "local_x.json", cli_session_id=CLI, title="أداة البروكسيات", cwd="D:\\proj",
            last_activity="", sort_ts=0.0, raw_tokens=110_000, raw_bytes=0, is_compact=False)

    def test_session_runs_reads_the_registry_and_names_each_account(self) -> None:
        self._register(101, CLI, "busy")        # isolated account
        self._register(102, CLI, "idle")        # the original sign-in
        self._register(103, CLI, "idle")        # a terminal `claude`
        self._register(104, CLI, "busy")        # crashed: its process is gone
        self._register(105, OTHER, "busy")      # another conversation
        (self.running / "106.json").write_text("{not json", encoding="utf-8")
        procs = [(101, 1, self._exe("Work"), ""), (102, 1, self._exe(studio_core.MAIN_KEY), ""),
                 (103, 1, "C:\\Users\\me\\.local\\bin\\claude.exe", ""), (105, 1, self._exe("Dev"), "")]
        with mock.patch.object(studio_core.winproc, "list_processes", return_value=procs):
            runs = studio_core.session_runs(CLI)
        self.assertEqual(sorted(runs, key=lambda r: r.key), sorted([
            studio_core.SessionRun("Work", True), studio_core.SessionRun(studio_core.MAIN_KEY, False),
            studio_core.SessionRun("", False)], key=lambda r: r.key))

    def test_running_sessions_reads_the_registry_once_for_a_whole_list(self) -> None:
        self._register(101, CLI, "busy")
        self._register(102, OTHER, "idle")
        self._register(103, OTHER, "busy")      # its process is gone
        procs = [(101, 1, self._exe("Work"), ""), (102, 1, self._exe("Dev"), "")]
        with mock.patch.object(studio_core.winproc, "list_processes", return_value=procs) as scan:
            runs = studio_core.running_sessions()
        scan.assert_called_once()
        self.assertEqual(runs, {CLI: [studio_core.SessionRun("Work", True)],
                                OTHER: [studio_core.SessionRun("Dev", False)]})
        self.assertEqual(studio_core.busy_where(runs[CLI]), "Work")
        self.assertEqual(studio_core.busy_where(runs[OTHER]), "")

    def test_no_registry_entry_means_no_process_scan(self) -> None:
        with mock.patch.object(studio_core.winproc, "list_processes") as scan:
            self.assertEqual(studio_core.session_runs(CLI), [])
        scan.assert_not_called()

    def test_a_busy_session_is_refused_and_nothing_is_opened(self) -> None:
        with mock.patch.object(studio_core, "find_cli_jsonl_path", return_value=self.root / f"{CLI}.jsonl"), \
                mock.patch.object(studio_core, "session_runs", return_value=[studio_core.SessionRun("Work", True)]), \
                mock.patch.object(studio_core, "open_link_in_account") as opened:
            with self.assertRaises(RuntimeError) as err:
                studio_core.resume_in_account(self._session(), "Dev")
        self.assertIn("تعمل الآن في Work", str(err.exception))
        opened.assert_not_called()
        self.assertEqual(studio_core.relay_history(), [])

    def test_an_idle_session_opens_in_the_target_and_is_logged(self) -> None:
        with mock.patch.object(studio_core, "find_cli_jsonl_path", return_value=self.root / f"{CLI}.jsonl"), \
                mock.patch.object(studio_core, "session_runs", return_value=[studio_core.SessionRun("Work", False)]), \
                mock.patch.object(studio_core, "deliver_session", return_value="opened") as deliver, \
                mock.patch.object(studio_core, "relay_code_session") as copy:
            res = studio_core.resume_in_account(self._session(), "Dev")
        self.assertEqual(deliver.call_args.args[:2], ("Dev", CLI))
        copy.assert_not_called()                 # the fallback only runs when the link is not taken
        self.assertEqual((res["status"], res["source_open"]), ("opened", True))
        hist = studio_core.relay_history()
        self.assertEqual([(h["mode"], h["target_key"], h["exists"], h["undoable"]) for h in hist],
                         [("resume", "Dev", True, False)])

    def test_when_the_link_is_not_taken_the_entry_is_copied_the_old_way(self) -> None:
        def not_taken(key, cli, fallback, timeout):
            return "written" if fallback() else "not_opened"

        with mock.patch.object(studio_core, "find_cli_jsonl_path", return_value=self.root / f"{CLI}.jsonl"), \
                mock.patch.object(studio_core, "session_runs", return_value=[]), \
                mock.patch.object(studio_core, "deliver_session", side_effect=not_taken), \
                mock.patch.object(studio_core, "relay_code_session", return_value="copied") as copy:
            res = studio_core.resume_in_account(self._session(), "Dev")
        copy.assert_called_once()
        self.assertEqual((res["status"], res["source_open"]), ("written", False))
        self.assertEqual(studio_core.relay_history(), [])       # the old copy logs itself ("raw")

    def test_same_account_and_missing_transcript_are_refused(self) -> None:
        with mock.patch.object(studio_core, "open_link_in_account") as opened:
            with self.assertRaises(ValueError):
                studio_core.resume_in_account(self._session("Dev"), "Dev")
            with mock.patch.object(studio_core, "find_cli_jsonl_path", return_value=None):
                with self.assertRaises(RuntimeError):
                    studio_core.resume_in_account(self._session(), "Dev")
        opened.assert_not_called()

    def test_only_a_real_session_id_becomes_a_link(self) -> None:
        with mock.patch.object(studio_core, "open_link_in_account") as opened:
            for bad in ("", "last", "local_" + CLI, CLI + "&x=1", "../" + CLI):
                with self.assertRaises(ValueError):
                    studio_core.open_session_in_account("Dev", bad)
            studio_core.open_session_in_account("Dev", CLI.upper())
        opened.assert_called_once_with("Dev", f"claude://resume?session={CLI.upper()}")

    def test_the_link_reaches_main_without_a_profile_folder(self) -> None:
        exe = self.root / "claude.exe"
        with mock.patch.object(engine, "find_app_exe", return_value=exe), \
                mock.patch.object(studio_core.detached, "spawn") as spawn:
            studio_core.open_link_in_account(studio_core.MAIN_KEY, f"claude://resume?session={CLI}")
        self.assertEqual(spawn.call_args.args[0], [str(exe), "--", f"claude://resume?session={CLI}"])
        self.assertIsNone(spawn.call_args.args[1])                     # Main: no environment of our own

    def test_the_link_reaches_an_isolated_account_through_its_profile(self) -> None:
        with mock.patch.object(studio_core, "find_profile_windows", return_value={"Dev": [1]}), \
                mock.patch.object(studio_core, "launch_with_callback") as launch, \
                mock.patch.object(studio_core.threading, "Thread") as thread:
            studio_core.open_link_in_account("Dev", f"claude://resume?session={CLI}")
        launch.assert_called_once_with("Dev", f"claude://resume?session={CLI}")
        thread.assert_not_called()               # already open: its window is stamped already


class DeliverTests(unittest.TestCase):
    """deliver_session: the resume link first, the old way only when Desktop did not take it."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "claude-code-sessions" / "acct" / "org"
        self.folder.mkdir(parents=True)
        for p in (
            mock.patch.object(studio_core, "_account_session_dirs", return_value=[self.folder]),
            mock.patch.object(studio_core.time, "sleep"),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.fallback = mock.Mock(return_value=True)

    def _entry(self, name: str, cli: str = CLI) -> None:
        (self.folder / name).write_text(json.dumps({"cliSessionId": cli}), encoding="utf-8")

    def test_an_account_that_already_lists_it_just_opens_it(self) -> None:
        self._entry("local_1111.json")                 # its own entry under another name
        with mock.patch.object(studio_core, "open_link_in_account") as opened:
            self.assertEqual(studio_core.deliver_session("Dev", CLI, self.fallback, timeout=0), "opened")
        opened.assert_called_once()
        self.fallback.assert_not_called()

    def test_the_entry_desktop_writes_means_it_took_the_link(self) -> None:
        with mock.patch.object(studio_core, "open_link_in_account",
                               side_effect=lambda *_: self._entry(f"local_{CLI}.json")):
            self.assertEqual(studio_core.deliver_session("Dev", CLI, self.fallback, timeout=5), "opened")
        self.fallback.assert_not_called()

    def test_no_entry_in_time_runs_the_fallback(self) -> None:
        self._entry("local_2222.json", OTHER)
        with mock.patch.object(studio_core, "open_link_in_account"):
            self.assertEqual(studio_core.deliver_session("Dev", CLI, self.fallback, timeout=0), "written")
            self.fallback.assert_called_once()
            self.assertEqual(studio_core.deliver_session("Dev", CLI, mock.Mock(return_value=False), timeout=0),
                             "not_opened")
            self.assertEqual(studio_core.deliver_session("Dev", CLI, None, timeout=0), "not_opened")

    def test_main_is_never_written_to(self) -> None:
        with mock.patch.object(studio_core, "open_link_in_account"):
            self.assertEqual(studio_core.deliver_session(studio_core.MAIN_KEY, CLI, self.fallback, timeout=0),
                             "not_opened")
        self.fallback.assert_not_called()
        with self.assertRaises(ValueError):
            studio_core.relay_code_session(mock.Mock(), studio_core.MAIN_KEY)

    def test_write_relay_entry_writes_the_skipped_entry_once(self) -> None:
        dest = self.folder / f"local_{CLI}.json"
        res = {"dest_file": str(dest), "entry": {"sessionId": f"local_{CLI}", "cliSessionId": CLI}}
        self.assertTrue(studio_core.write_relay_entry(res))
        self.assertEqual(json.loads(dest.read_text(encoding="utf-8"))["sessionId"], f"local_{CLI}")
        dest.write_text("{}", encoding="utf-8")
        self.assertTrue(studio_core.write_relay_entry(res))     # never overwrites one already there
        self.assertEqual(dest.read_text(encoding="utf-8"), "{}")
        self.assertFalse(studio_core.write_relay_entry({"dest_file": str(dest)}))


class ArchiveTests(unittest.TestCase):
    """Archiving the session a move left behind, in its own account only."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "claude-code-sessions" / "acct" / "org"
        self.folder.mkdir(parents=True)
        self.entry = self.folder / "local_aaaa.json"
        self.entry.write_text(json.dumps({"sessionId": "local_aaaa", "cliSessionId": CLI, "isArchived": False,
                                          "title": "t"}), encoding="utf-8")
        self.running = self.root / "sessions"
        self.running.mkdir()
        for p in (
            mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "data" / "studio_meta.json"),
            mock.patch.object(studio_core, "_RUNNING_DIR", self.running),
            mock.patch.object(engine, "PROJECT_DIR", self.root),
        ):
            p.start()
            self.addCleanup(p.stop)

    def _session(self, source: str = "Work") -> studio_core.CodeSessionEntry:
        return studio_core.CodeSessionEntry(
            source_key=source, source_name=source, account_uuid="acct", org_uuid="org", filename=self.entry.name,
            file_path=self.entry, cli_session_id=CLI, title="t", cwd="D:\\proj",
            last_activity="", sort_ts=0.0, raw_tokens=0, raw_bytes=0, is_compact=False)

    def _data(self) -> dict:
        return json.loads(self.entry.read_text(encoding="utf-8"))

    def _idx(self) -> dict:
        return json.loads((self.folder / studio_core.ARCHIVE_INDEX).read_text(encoding="utf-8"))

    def test_archive_writes_both_marks_and_restore_clears_them(self) -> None:
        (self.folder / studio_core.ARCHIVE_INDEX).write_text('{"v":1,"archived":["local_bbbb"]}', encoding="utf-8")
        self.assertTrue(studio_core.set_session_archived(self.entry, True))
        data = self._data()
        self.assertIs(data["isArchived"], True)
        self.assertIsInstance(data["archiveSetAtMs"], int)
        self.assertEqual(data["title"], "t")                               # nothing else changes
        self.assertEqual(self._idx(), {"v": 1, "archived": ["local_aaaa", "local_bbbb"]})
        self.assertFalse(studio_core.set_session_archived(self.entry, True))     # already archived
        self.assertTrue(studio_core.set_session_archived(self.entry, False))
        self.assertIs(self._data()["isArchived"], False)
        self.assertEqual(self._idx(), {"v": 1, "archived": ["local_bbbb"]})

    def test_no_index_is_created_and_a_bad_file_is_refused(self) -> None:
        studio_core.set_session_archived(self.entry, True)
        self.assertFalse((self.folder / studio_core.ARCHIVE_INDEX).exists())   # Desktop reads every entry then
        bad = self.folder / "local_cccc.json"
        bad.write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            studio_core.set_session_archived(bad, True)

    def _archive(self, *, windows: dict, runs: list, turn: bool, source: str = "Work") -> str:
        with mock.patch.object(studio_core, "find_profile_windows", return_value=windows), \
                mock.patch.object(studio_core, "session_runs", return_value=runs), \
                mock.patch.object(studio_core, "_account_running_turn", return_value=turn):
            return studio_core.archive_left_session(self._session(source))

    def test_main_and_a_running_session_are_left_alone(self) -> None:
        self.assertEqual(self._archive(windows={}, runs=[], turn=False, source=studio_core.MAIN_KEY), "main")
        self.assertEqual(self._archive(windows={}, runs=[studio_core.SessionRun("Work", True)], turn=True), "running")
        self.assertIs(self._data()["isArchived"], False)

    def test_what_the_source_window_needs(self) -> None:
        self.assertEqual(self._archive(windows={}, runs=[], turn=False), "done")
        self.assertIs(self._data()["isArchived"], True)
        studio_core.set_session_archived(self.entry, False)
        idle_elsewhere = [studio_core.SessionRun("Dev", True)]       # answering in another account: fine
        # the source window is open: never touched, the archive waits for it to close
        self.assertEqual(self._archive(windows={"Work": [1]}, runs=idle_elsewhere, turn=False), "pending")
        self.assertIs(self._data()["isArchived"], False)
        self.assertEqual([r["key"] for r in studio_core.pending_archives()], ["Work"])
        with mock.patch.object(studio_core, "find_profile_windows", return_value={"Work": [1]}):
            self.assertEqual(studio_core.apply_pending_archives(), 0)        # still open: nothing written
        self.assertIs(self._data()["isArchived"], False)
        with mock.patch.object(studio_core, "find_profile_windows", return_value={}):
            self.assertEqual(studio_core.apply_pending_archives(), 1)        # closed: archived for its next start
        self.assertIs(self._data()["isArchived"], True)
        self.assertEqual(studio_core.pending_archives(), [])

    def test_undo_before_the_window_closed_drops_the_waiting_archive(self) -> None:
        self.assertEqual(self._archive(windows={"Work": [1]}, runs=[], turn=False), "pending")
        studio_core.set_session_archived(self.entry, False)                  # what undo_relay does
        self.assertEqual(studio_core.pending_archives(), [])
        with mock.patch.object(studio_core, "find_profile_windows", return_value={}):
            self.assertEqual(studio_core.apply_pending_archives(), 0)
        self.assertIs(self._data()["isArchived"], False)

    def test_the_restart_rewrites_the_archive_while_the_window_is_closed(self) -> None:
        studio_core.set_session_archived(self.entry, True)
        self.entry.write_text(json.dumps({"sessionId": "local_aaaa", "isArchived": False}), encoding="utf-8")
        order = []
        with mock.patch.object(studio_core, "_account_pids", return_value=[]), \
                mock.patch.object(studio_core, "close_account", side_effect=lambda k: order.append("close")), \
                mock.patch.object(studio_core, "focus_or_launch_account",
                                  side_effect=lambda k, **_: order.append(("open", self._data()["isArchived"]))):
            studio_core.restart_account("Work", between=studio_core.archive_later(self._session()))
            with self.assertRaises(RuntimeError):
                studio_core.restart_account("Work", between=mock.Mock(side_effect=RuntimeError("x")))
        self.assertEqual(order, ["close", ("open", True), "close", ("open", True)])   # always reopened

    def test_the_new_account_comes_back_in_front_of_the_relaunched_one(self) -> None:
        user32 = mock.Mock()
        user32.GetForegroundWindow.side_effect = [5, 11]           # still elsewhere, then the relaunched window
        with mock.patch.object(studio_core, "_USER32", user32), \
                mock.patch.object(studio_core, "find_profile_windows", return_value={"Work": [11], "Dev": [22]}), \
                mock.patch.object(studio_core, "focus_hwnd", return_value=True) as focus, \
                mock.patch.object(studio_core.time, "sleep"):
            self.assertTrue(studio_core.front_again("Work", "Dev", timeout=60))
        focus.assert_called_once_with(22)

    def test_a_window_the_user_picked_stays_in_front(self) -> None:
        user32 = mock.Mock()
        user32.GetForegroundWindow.return_value = 5                 # never the relaunched window
        with mock.patch.object(studio_core, "_USER32", user32), \
                mock.patch.object(studio_core, "find_profile_windows", return_value={"Work": [11], "Dev": [22]}), \
                mock.patch.object(studio_core, "focus_hwnd") as focus:
            self.assertFalse(studio_core.front_again("Work", "Dev", timeout=0))
        focus.assert_not_called()

    def test_archiving_on_move_is_on_by_default_and_an_off_stays_off(self) -> None:
        self.assertIs(studio_core.archive_on_move(), True)                      # a fresh install
        studio_core.set_studio_pref("relay_archive_source", False)
        self.assertIs(studio_core.archive_on_move(), False)                     # the owner's "off" wins

    def test_an_install_that_had_it_off_by_the_old_default_gets_it_on_once(self) -> None:
        studio_core.set_studio_pref("relay_archive_source", False)              # saved before 1.0.8
        self.assertIs(studio_core.archive_on_move(), True)
        self.assertIs(studio_core.get_studio_pref("relay_archive_source"), True)

    def test_the_ui_archives_only_when_asked_and_once_the_target_has_it(self) -> None:
        import studio_ui

        with mock.patch.object(studio_core, "archive_left_session", return_value="pending") as archive:
            res: dict = {}
            studio_core.archive_on_move()                                       # on by default, once
            studio_core.set_studio_pref("relay_archive_source", False)          # the owner turned it off
            studio_ui.archive_old_session(self._session(), res, "opened")
            self.assertEqual(res, {})
            studio_core.set_studio_pref("relay_archive_source", True)
            studio_ui.archive_old_session(self._session(), res, "not_opened")   # the target does not have it
            self.assertEqual(res, {})
            studio_ui.archive_old_session(self._session(), res, "opened")
            self.assertEqual(res, {"archive": "pending"})
        archive.assert_called_once()
        with mock.patch.object(studio_ui, "_restart_in_background") as restart:
            note = studio_ui.finish_archive(None, self._session(), "Dev", res, "Work")
        restart.assert_not_called()                                   # a move never closes a window
        self.assertIn("Work", note)
        self.assertIn("x", studio_ui.finish_archive(None, self._session(), "Dev", {"archive_error": "x"}, "Work"))
        self.assertEqual(studio_ui.finish_archive(None, self._session(), "Dev", {}, "Work"), "")

    def test_running_turn_is_per_account(self) -> None:
        (self.running / "7.json").write_text(json.dumps({"pid": 7, "status": "busy", "sessionId": OTHER}), encoding="utf-8")
        (self.running / "8.json").write_text(json.dumps({"pid": 8, "status": "idle", "sessionId": CLI}), encoding="utf-8")
        exe = str(self.root / engine.CLAUDE.profiles_dirname / "{0}" / "claude-code" / "claude.exe")
        procs = [(7, 1, exe.format("Dev"), ""), (8, 1, exe.format("Work"), "")]
        with mock.patch.object(studio_core.winproc, "list_processes", return_value=procs):
            self.assertTrue(studio_core._account_running_turn("Dev"))
            self.assertFalse(studio_core._account_running_turn("Work"))

    def test_undo_brings_the_archived_original_back(self) -> None:
        copy = self.root / "local_copy.json"
        copy.write_text("{}", encoding="utf-8")
        meta = {
            "compact_relays": {OTHER: {"title": "t", "source_key": "Work", "target_key": "Dev", "ts": 2.0,
                                       "mode": "compact", "dest_file": str(copy), "source_file": str(self.entry)}},
            "relay_log": [{"title": "t", "source_key": "Work", "target_key": "Dev", "ts": 1.0, "mode": "resume",
                           "cli": CLI, "source_file": str(self.entry)}],
        }
        studio_core.save_studio_meta(meta)
        self.assertEqual(self._archive(windows={}, runs=[], turn=False), "done")
        hist = {h["mode"]: h for h in studio_core.relay_history()}
        self.assertTrue(hist["compact"]["archived_source"])                  # only the newest move of it
        self.assertNotIn("archived_source", hist["resume"])
        self.assertFalse(hist["resume"]["undoable"])

        studio_core.undo_relay(hist["compact"])
        self.assertFalse(copy.exists())
        self.assertIs(self._data()["isArchived"], False)
        self.assertEqual([h["mode"] for h in studio_core.relay_history()], ["resume"])

        self.assertEqual(self._archive(windows={}, runs=[], turn=False), "done")   # now the resume is newest
        resume = studio_core.relay_history()[0]
        self.assertTrue(resume["undoable"])
        studio_core.undo_relay(resume)
        self.assertIs(self._data()["isArchived"], False)
        after = studio_core.relay_history()
        self.assertEqual(len(after), 1)                                    # the move itself stays
        self.assertFalse(after[0]["undoable"])

    def test_undo_removes_a_copy_an_open_window_would_write_back(self) -> None:
        """Live check 2026-12-07: the target's open Claude Desktop had the copy open, wrote its entry
        back right after undo deleted it, and listed a session whose transcript was gone."""
        from types import SimpleNamespace

        from PySide6.QtWidgets import QMessageBox

        import studio_ui

        copy, talk = self.root / "local_copy.json", self.root / "copy.jsonl"

        def fresh() -> dict:
            copy.write_text("{}", encoding="utf-8")
            talk.write_text("{}\n", encoding="utf-8")
            studio_core.save_studio_meta({"compact_relays": {OTHER: {
                "title": "t", "source_key": "Work", "target_key": "Dev", "ts": 2.0, "mode": "compact",
                "dest_file": str(copy), "cli_jsonl": str(talk)}}})
            return studio_core.relay_history()[0]

        def dialog(entry: dict):
            return SimpleNamespace(history=SimpleNamespace(currentRow=lambda: 0), _history=[entry], _by_key={},
                                   _has_copy=studio_ui.SessionRelayDialog._has_copy, _show_history=lambda: None)

        entry = fresh()
        with mock.patch.object(studio_core, "window_plan", return_value="restart"), \
                mock.patch.object(studio_ui, "ask", return_value=QMessageBox.StandardButton.Yes) as ask, \
                mock.patch.object(studio_ui, "_restart_in_background") as restart:
            studio_ui.SessionRelayDialog._on_undo(dialog(entry))
        self.assertIn("Dev", ask.call_args.args[2])                        # says that window restarts
        self.assertFalse(copy.exists() or talk.exists())
        self.assertEqual(studio_core.relay_history(), [])
        key, between = restart.call_args.args[1:]
        self.assertEqual(key, "Dev")
        copy.write_text("{}", encoding="utf-8")                           # the window wrote it back
        self.assertTrue(between())
        self.assertFalse(copy.exists())

        entry = fresh()                                                     # a session answers there
        with mock.patch.object(studio_core, "window_plan", return_value="later"), \
                mock.patch.object(studio_ui, "warn") as warn, mock.patch.object(studio_ui, "ask") as ask:
            studio_ui.SessionRelayDialog._on_undo(dialog(entry))
        warn.assert_called_once()
        ask.assert_not_called()
        self.assertTrue(copy.exists() and talk.exists())                   # nothing deleted under it


if __name__ == "__main__":
    unittest.main()
