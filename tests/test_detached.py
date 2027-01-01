# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Each account's Claude starts as a program of its own (no living parent), so "End task" on one
ends that account only and closing the studio closes none of them."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import detached  # noqa: E402


class RelayTests(unittest.TestCase):
    def test_the_relay_starts_exactly_the_command_it_was_given(self):
        with mock.patch.object(detached.subprocess, "Popen") as popen:
            self.assertEqual(detached.relay(json.dumps(["C:/claude.exe", "--user-data-dir=D:/x y's", "--", "claude://a?b&c"])), 0)
        self.assertEqual(popen.call_args.args[0], ["C:/claude.exe", "--user-data-dir=D:/x y's", "--", "claude://a?b&c"])

    def test_a_bad_payload_starts_nothing(self):
        with mock.patch.object(detached.subprocess, "Popen") as popen:
            for bad in ("not json", "{}", "[]", "[1, 2]"):
                self.assertEqual(detached.relay(bad), 2)
        popen.assert_not_called()

    def test_built_app_relays_through_itself(self):
        with mock.patch.object(detached.sys, "frozen", True, create=True), \
                mock.patch.object(detached.sys, "executable", "C:/Cladx/CladxSwitcher.exe"):
            cmd = detached.relay_command(["a.exe", "b"])
        self.assertEqual(cmd[:2], ["C:/Cladx/CladxSwitcher.exe", detached.FLAG])
        self.assertEqual(json.loads(cmd[2]), ["a.exe", "b"])

    def test_a_failed_relay_still_starts_it_directly(self):
        failing = mock.Mock()
        failing.wait.return_value = 1
        with mock.patch.object(detached.subprocess, "Popen", side_effect=[failing, mock.Mock()]) as popen:
            detached.spawn(["a.exe"], {"X": "1"})
        self.assertEqual(popen.call_args_list[1].args[0], ["a.exe"])
        self.assertEqual(popen.call_args_list[1].kwargs["env"], {"X": "1"})

    def test_a_slow_relay_is_not_doubled(self):
        slow = mock.Mock()
        slow.wait.side_effect = subprocess.TimeoutExpired("relay", 8)
        with mock.patch.object(detached.subprocess, "Popen", side_effect=[slow]) as popen:
            detached.spawn(["a.exe"])
        self.assertEqual(popen.call_count, 1)

    @unittest.skipUnless(os.name == "nt", "Windows process tree")
    def test_the_program_outlives_its_relay_and_keeps_its_environment(self):
        out = Path(tempfile.mkdtemp()) / "env.txt"
        code = f"import os;open(r'{out}','w').write(os.environ.get('CLADX_T','missing')+' '+str(os.getppid()))"
        detached.spawn([sys.executable, "-c", code], dict(os.environ, CLADX_T="passed"))
        for _ in range(50):
            if out.exists() and out.read_text():
                break
            time.sleep(0.1)
        value, parent = out.read_text().split()
        self.assertEqual(value, "passed")
        self.assertNotEqual(int(parent), os.getpid())          # started by the relay, not by us


class OutsideTheJobTests(unittest.TestCase):
    """A Claude started from inside a Claude Code session must not die with that session's window."""

    def _file(self, payload: dict) -> str:
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        self.addCleanup(lambda: [os.path.exists(x) and os.remove(x) for x in (path, path + ".taken")])
        return path

    def test_the_relay_takes_its_launch_from_a_file_once_and_applies_the_environment(self):
        path = self._file({"args": ["C:/c/claude.exe", "--user-data-dir=D:/p"], "env": {"LOCALAPPDATA": "D:/p/l"}})
        with mock.patch.object(detached.subprocess, "Popen") as popen:
            self.assertEqual(detached.relay("@" + path), 0)
            self.assertEqual(detached.relay("@" + path), 3)          # taken: a second relay does nothing
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0], ["C:/c/claude.exe", "--user-data-dir=D:/p"])
        self.assertEqual(popen.call_args.kwargs["env"]["LOCALAPPDATA"], "D:/p/l")
        self.assertFalse(os.path.exists(path))

    def test_a_job_that_keeps_its_programs_sends_the_launch_through_the_shell(self):
        with mock.patch.object(detached.subprocess, "Popen", side_effect=PermissionError(13, "denied")) as popen,                 mock.patch.object(detached, "spawn_via_shell", return_value=True) as shell:
            detached.spawn(["C:/c/claude.exe"], {"X": "1"})
        self.assertTrue(popen.call_args.kwargs["creationflags"] & detached._BREAKAWAY)
        shell.assert_called_once_with(["C:/c/claude.exe"], {"X": "1"})
        self.assertEqual(popen.call_count, 1)                         # not started a second time

    def test_a_shell_that_never_opened_it_gives_the_launch_back(self):
        opened = []
        started = detached.spawn_via_shell(["C:/c/claude.exe"], dict(os.environ, X="1"), wait=0.2,
                                           opener=opened.append)
        self.assertFalse(started)                                     # nothing took it: the caller starts it
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].endswith(".lnk"))
        self.assertFalse(os.path.exists(opened[0]))                   # the shortcut is gone again
        self.assertFalse(os.path.exists(opened[0][:-4] + ".json"))    # and the launch file with it

    def test_a_shell_that_opened_it_counts_as_started(self):
        def open_and_relay(lnk: str) -> None:
            with mock.patch.object(detached.subprocess, "Popen"):
                detached.relay("@" + lnk[:-4] + ".json")
        self.assertTrue(detached.spawn_via_shell(["C:/c/claude.exe"], None, wait=2, opener=open_and_relay))

    def test_a_program_windows_refuses_is_never_taken_for_started(self):
        """The relay took the launch, then Windows refused the program: the caller must hear it."""
        def open_and_relay(lnk: str) -> None:
            with mock.patch.object(detached.subprocess, "Popen", side_effect=OSError(22, "updating", None, 15616)):
                detached.relay("@" + lnk[:-4] + ".json")
        before = set(os.listdir(tempfile.gettempdir()))
        self.assertFalse(detached.spawn_via_shell(["C:/c/claude.exe"], None, wait=2, opener=open_and_relay))
        left = [n for n in set(os.listdir(tempfile.gettempdir())) - before if n.startswith("cladx-spawn-")]
        self.assertEqual(left, [])

    def test_a_relay_that_says_nothing_is_not_doubled(self):
        with mock.patch.object(detached, "OUTCOME_WAIT", 0.1):
            self.assertTrue(detached.spawn_via_shell(["C:/c/claude.exe"], None, wait=2,
                                                     opener=lambda lnk: os.remove(lnk[:-4] + ".json")))


if __name__ == "__main__":
    unittest.main()
