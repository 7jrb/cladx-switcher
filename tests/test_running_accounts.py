# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Which accounts are running, whatever their windows show and however Claude was installed, and
what that decides: nothing is written into the session files of a Claude that is still running."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import engine  # noqa: E402
import move_all  # noqa: E402
import studio_core  # noqa: E402
import winproc  # noqa: E402


class _PC(unittest.TestCase):
    """A PC of the test's own: accounts in a temp folder, and only the processes a test starts."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profiles = self.root / engine.CLAUDE.profiles_dirname
        self.claude = self.root / "WindowsApps" / "Claude_1.2.3.0_x64__pzs8sxrjxfjjc" / "app" / "claude.exe"
        self.procs: list[tuple[int, int, str, str]] = []
        for p in (mock.patch.object(engine, "PROJECT_DIR", self.root),
                  mock.patch.object(engine, "PROFILES_DIR", self.profiles),
                  mock.patch.object(engine, "STATE_FILE", self.root / "data" / "state.json"),
                  mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "data" / "studio_meta.json"),
                  mock.patch.object(studio_core.session_format, "_enabled", False),   # cladx's tests switch it on
                  mock.patch.object(studio_core.winproc, "list_processes",
                                    side_effect=lambda name: list(self.procs) if name == "claude.exe" else [])):
            p.start()
            self.addCleanup(p.stop)

    def start(self, pid: int, key: str, *, kind: str = "", parent: int = 1) -> None:
        """A Claude Desktop process of this account (`kind`: a helper of it, such as "renderer")."""
        cmd = f'"{self.claude}"'
        if key != studio_core.MAIN_KEY:
            cmd += f' "--user-data-dir={self.profiles / key}"'
        self.procs.append((pid, parent, str(self.claude), cmd + (f" --type={kind}" if kind else "")))


class InstallKindTests(_PC):
    """Claude Desktop from the old installer, or located by hand, is Claude Desktop too."""

    def _install(self, folder: Path) -> None:
        self.claude = folder / "claude.exe"
        (folder / "resources").mkdir(parents=True)
        (folder / "resources" / "app.asar").write_bytes(b"")
        self.claude.write_bytes(b"MZ")

    def _claude_code(self, pid: int, parent: int, folder: Path) -> None:
        """Claude Code's own claude.exe, as each account keeps it in its profile."""
        exe = folder / "claude-code" / "2.1.335" / "abc" / "claude.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
        self.procs.append((pid, parent, str(exe), f'"{exe}" --output-format stream-json'))

    def _check(self) -> None:
        self.start(10, studio_core.MAIN_KEY)
        self.start(11, studio_core.MAIN_KEY, kind="gpu-process", parent=10)
        self.start(20, "Work")
        self.start(21, "Work", kind="renderer", parent=20)
        self._claude_code(22, 20, self.profiles / "Work")
        self._claude_code(30, 1, self.root / "terminal")
        self.assertEqual(studio_core.map_running_profiles(), (
            {"Work": [20]}, [10], {10: studio_core.MAIN_KEY, 11: studio_core.MAIN_KEY, 20: "Work", 21: "Work"}))
        self.assertEqual(engine.running_instances(engine.CLAUDE), ({"Work": [20, 21]}, [10]))

    def test_the_old_installers_claude_is_seen_running(self) -> None:
        self._install(self.root / "AnthropicClaude" / "app-1.2.3")
        self._check()

    def test_a_claude_located_by_hand_is_seen_running(self) -> None:
        self._install(self.root / "My apps" / "Claude portable")
        self._check()

    def test_the_packaged_claude_is_seen_running(self) -> None:
        self._check()                              # its folder needs no look on the disk


class EndedProcessTests(unittest.TestCase):
    """Windows lists a process that has just ended a moment longer, without its command line: that must
    not read as "cannot be listed", which starts PowerShell for the whole list."""

    def _listed(self, ended: bool) -> bool:
        with mock.patch.object(winproc, "_command_line", return_value=""), \
                mock.patch.object(winproc, "_ended", return_value=ended):
            return os.getpid() in [row[0] for row in winproc.list_processes(Path(sys.executable).name) or []]

    def test_an_ended_process_is_left_out_and_an_unreadable_one_is_not(self) -> None:
        self.assertFalse(self._listed(ended=True))
        self.assertTrue(self._listed(ended=False))

    def test_ended_is_what_windows_says(self) -> None:
        child = subprocess.Popen([sys.executable, "-c", "pass"], creationflags=engine.NO_WINDOW)
        child.wait()
        self.assertTrue(winproc._ended(int(child._handle)))
        self.assertFalse(winproc._ended(winproc._K32.GetCurrentProcess()))


CLI = "0468944c-a67b-4bd7-8a2e-34a82f4bafeb"


class _Accounts(_PC):
    """Two accounts, Work and Dev, with their Code tab opened once; no window of theirs shows."""

    def setUp(self) -> None:
        super().setUp()
        self.registry = self.root / "sessions"
        self.registry.mkdir()
        self.jsonl = self.root / f"{CLI}.jsonl"
        self.jsonl.write_text("", encoding="utf-8")
        self.opened: list[str] = []
        self.restarted: list[str] = []
        for key in ("Work", "Dev"):
            self.folder(key).mkdir(parents=True)

        def restart(key, between=None):
            self.restarted.append(key)
            between()

        for p in (mock.patch.object(engine, "default_slot_dir", return_value=None),
                  mock.patch.object(studio_core, "_RUNNING_DIR", self.registry),
                  mock.patch.object(studio_core, "find_profile_windows", return_value={}),
                  mock.patch.object(studio_core, "find_cli_jsonl_path", return_value=self.jsonl),
                  mock.patch.object(studio_core, "open_link_in_account", side_effect=self._open),
                  mock.patch.object(studio_core, "focus_or_launch_account"),
                  mock.patch.object(studio_core, "front_again"),
                  mock.patch.object(studio_core, "restart_account", side_effect=restart)):
            p.start()
            self.addCleanup(p.stop)

    def folder(self, key: str) -> Path:
        return self.profiles / key / "claude-code-sessions" / "acct" / "org"

    def entry(self, key: str, name: str = "local_s1.json", cli: str = CLI) -> Path:
        path = self.folder(key) / name
        path.write_text(json.dumps({"sessionId": path.stem, "cliSessionId": cli, "title": "t", "cwd": "D:\\p",
                                    "model": "claude-opus-5", "effort": "xhigh", "isArchived": False}),
                        encoding="utf-8")
        return path

    def quit(self, key: str) -> None:
        self.procs = [p for p in self.procs if f"{self.profiles / key}\"" not in p[3]]

    def session(self, key: str) -> studio_core.CodeSessionEntry:
        return next(s for s in studio_core.list_code_sessions() if s.source_key == key)

    def _open(self, key: str, _url: str) -> None:
        """What Claude Desktop does with the resume link: list the conversation, if it did not yet."""
        self.opened.append(key)
        if not studio_core._lists_session([self.folder(key)], CLI):
            (self.folder(key) / f"local_{CLI}.json").write_text(
                json.dumps({"cliSessionId": CLI, "model": "claude-haiku-5-5"}), encoding="utf-8")

    @staticmethod
    def data(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))


class HiddenInTheTrayTests(_Accounts):
    """X on a Claude window only hides it to the tray: that account is running, not closed."""

    def test_the_plan_for_an_account_follows_its_process_not_its_window(self) -> None:
        self.assertEqual(studio_core.window_plan("Work"), "done")
        self.start(20, "Work")
        self.assertEqual(studio_core.window_plan("Work"), "restart")
        self.assertEqual(studio_core.window_plan("Dev"), "done")
        (self.registry / "7.json").write_text(json.dumps({"pid": 7, "status": "busy", "sessionId": CLI}),
                                              encoding="utf-8")
        self.procs.append((7, 20, str(self.profiles / "Work" / "claude-code" / "claude.exe"), "claude.exe"))
        self.assertEqual(studio_core.window_plan("Work"), "later")

    def test_processes_that_cannot_be_listed_count_as_running(self) -> None:
        with mock.patch.object(engine, "_processes", side_effect=engine.ProcessScanFailed("Claude")):
            self.assertTrue(studio_core.account_running("Work"))

    def test_an_archive_waits_until_the_hidden_claude_has_ended(self) -> None:
        old = self.entry("Work")
        self.start(20, "Work")
        self.start(21, "Work", kind="renderer", parent=20)
        self.assertEqual(studio_core.archive_left_session(self.session("Work")), "pending")
        self.assertEqual(studio_core.apply_pending_archives(), 0)
        self.assertIs(self.data(old)["isArchived"], False)
        self.quit("Work")
        self.assertEqual(studio_core.apply_pending_archives(), 1)
        self.assertIs(self.data(old)["isArchived"], True)

    def test_a_session_reaches_a_hidden_claude_through_the_link_only(self) -> None:
        self.entry("Work")
        self.start(30, "Dev")
        res = studio_core.resume_in_account(self.session("Work"), "Dev", timeout=0)
        self.assertEqual((res["status"], res["settings"]), ("opened", "later"))
        self.assertEqual(self.data(self.folder("Dev") / f"local_{CLI}.json"),       # as its Claude wrote it
                         {"cliSessionId": CLI, "model": "claude-haiku-5-5"})
        self.assertEqual(self.restarted, [])                                        # never closed for a move

    def test_a_summary_reaches_a_hidden_claude_through_the_link_only(self) -> None:
        self.start(30, "Dev")
        dest = self.folder("Dev") / f"local_{CLI}.json"
        res = {"cli": CLI, "model": "claude-opus-5", "effort": "xhigh", "dest_file": str(dest),
               "entry": {"cliSessionId": CLI, "model": "claude-opus-5"}}
        self.assertEqual(studio_core.deliver_compact(res, "Dev", timeout=0), ("opened", "later"))
        self.assertEqual(self.data(dest)["model"], "claude-haiku-5-5")

    def test_moving_everything_restarts_the_hidden_ones(self) -> None:
        self.entry("Work")
        self.start(20, "Work")
        self.start(30, "Dev")
        res = move_all.run(move_all.plan("Work", "Dev", runs={}))
        self.assertEqual((res["target_how"], res["archived"], self.restarted), ("restart", "restart", ["Dev", "Work"]))


class MovedBackTests(_Accounts):
    """A session that returns to the account it left is not archived there when that Claude ends."""

    def setUp(self) -> None:
        super().setUp()
        self.old = self.entry("Work")
        self.start(20, "Work")
        studio_core.resume_in_account(self.session("Work"), "Dev", timeout=0)
        self.assertEqual(studio_core.archive_left_session(self.session("Work")), "pending")

    def _shown_in(self) -> list[str]:
        return [s.source_key for s in studio_core.list_code_sessions() if s.cli_session_id == CLI]

    def test_moving_back_to_an_open_account_drops_its_waiting_archive(self) -> None:
        back = self.session("Dev")
        self.assertEqual(studio_core.resume_in_account(back, "Work", timeout=0)["status"], "opened")
        self.assertEqual(studio_core.archive_left_session(back), "done")
        self.assertEqual(studio_core.pending_archives(), [])
        self.quit("Work")
        self.assertEqual(studio_core.apply_pending_archives(), 0)
        self.assertEqual(self._shown_in(), ["Work"])

    def test_one_left_waiting_by_an_earlier_version_is_dropped_too(self) -> None:
        row = studio_core.pending_archives()[0]
        meta = studio_core.load_studio_meta()
        meta["relay_log"].append({"mode": "resume", "cli": CLI, "source_key": "Dev", "target_key": "Work",
                                  "ts": row["ts"] + 60})
        studio_core.save_studio_meta(meta)
        self.quit("Work")
        self.assertEqual(studio_core.apply_pending_archives(), 0)
        self.assertEqual(studio_core.pending_archives(), [])
        self.assertIs(self.data(self.old)["isArchived"], False)

    def test_an_entry_held_by_another_program_keeps_waiting(self) -> None:
        self.quit("Work")
        read_text = Path.read_text

        def held(path, *args, **kwargs):
            if path == self.old:
                raise PermissionError(13, "held", str(path))
            return read_text(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", held):
            self.assertEqual(studio_core.apply_pending_archives(), 0)
        self.assertEqual(len(studio_core.pending_archives()), 1)
        self.assertEqual(studio_core.apply_pending_archives(), 1)
        self.assertIs(self.data(self.old)["isArchived"], True)

    def test_one_that_comes_back_while_the_archives_are_applied_is_left_alone(self) -> None:
        self.quit("Work")

        def running(key: str) -> bool:                 # the move back lands during the look at the processes
            studio_core._set_pending_archive(key, self.old, False)
            return False

        with mock.patch.object(studio_core, "account_running", side_effect=running):
            self.assertEqual(studio_core.apply_pending_archives(), 0)
        self.assertIs(self.data(self.old)["isArchived"], False)

    def test_another_conversation_delivered_there_leaves_it_waiting(self) -> None:
        other = "8c1eee47-0bc1-4c30-87ce-fe53ca0545e4"
        self.entry("Work", "local_s2.json", other)
        self.assertEqual(studio_core.deliver_session("Work", other, timeout=0), "opened")
        self.quit("Work")
        self.assertEqual(studio_core.apply_pending_archives(), 1)
        self.assertIs(self.data(self.old)["isArchived"], True)


if __name__ == "__main__":
    unittest.main()
