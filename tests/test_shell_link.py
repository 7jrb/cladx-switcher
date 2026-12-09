# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Shortcuts are written in-process (no PowerShell), from the UI thread or Setup's worker thread."""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import install_core  # noqa: E402
import shell_link  # noqa: E402


@unittest.skipUnless(os.name == "nt", "Windows shortcuts")
class ShellLinkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="Cladx Link "))
        self.target = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "notepad.exe"

    def _utf16(self, text: str) -> bytes:
        return text.encode("utf-16-le")

    def test_writes_target_arguments_folder_and_app_id(self):
        lnk = shell_link.write_shortcut(self.tmp / "new folder" / "Cladx Switcher.lnk", self.target,
                                        args='--profile "a b"', workdir=self.tmp, app_id="Nitax.Test.Id")
        data = lnk.read_bytes()
        self.assertEqual(data[:4], b"L\x00\x00\x00")                     # a shell link header
        for text in (str(self.target), '--profile "a b"', str(self.tmp), "Nitax.Test.Id"):
            self.assertIn(self._utf16(text), data, text)

    def test_works_from_a_worker_thread_and_never_starts_powershell(self):
        errors = []

        def work():
            try:
                install_core.write_shortcut(self.tmp / "Cladx Switcher.lnk", self.target, self.tmp)
            except Exception as exc:                                      # pragma: no cover - reported below
                errors.append(exc)

        with mock.patch("subprocess.run", side_effect=AssertionError("no PowerShell")), \
             mock.patch("subprocess.Popen", side_effect=AssertionError("no PowerShell")):
            worker = threading.Thread(target=work)
            worker.start()
            worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertIn(self._utf16(install_core.APP_ID), (self.tmp / "Cladx Switcher.lnk").read_bytes())

    def test_unwritable_place_raises_oserror(self):
        blocker = self.tmp / "file"
        blocker.write_text("x")
        with self.assertRaises(OSError):
            shell_link.write_shortcut(blocker / "x.lnk", self.target)


class RunningCopiesTests(unittest.TestCase):
    def test_only_copies_started_from_the_install_folder(self):
        folder = Path(tempfile.mkdtemp())
        rows = {"CladxSwitcher.exe": [(10, 1, str(folder / "CladxSwitcher.exe"), ""),
                                      (11, 1, str(folder.parent / "elsewhere" / "CladxSwitcher.exe"), "")],
                "cladx.exe": [(12, 1, str(folder / "cladx.exe"), ""), (13, 1, "", "")]}
        with mock.patch.object(install_core.winproc, "list_processes", side_effect=lambda name: rows[name]), \
             mock.patch("subprocess.run", side_effect=AssertionError("no PowerShell")):
            self.assertEqual(install_core.running_pids(folder), [10, 12])

    def test_native_listing_unavailable_means_nothing_running(self):
        with mock.patch.object(install_core.winproc, "list_processes", return_value=None):
            self.assertEqual(install_core.running_pids(Path(tempfile.mkdtemp())), [])


if __name__ == "__main__":
    unittest.main()
