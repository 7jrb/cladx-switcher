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


if __name__ == "__main__":
    unittest.main()
