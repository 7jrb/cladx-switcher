# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""tools/update_packaging.py rewrites the release lines of the package manifests, and only those."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import update_packaging as up  # noqa: E402

SETUP_SHA = "AB" * 32
SUMS = f"{SETUP_SHA.lower()}  CladxSwitcher-Setup-9.8.7.exe\r\n{'CD' * 32}  CladxSwitcher-9.8.7-win64.zip\r\n"


class WingetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "winget"
        shutil.copytree(up.WINGET, self.folder)

    def test_only_the_release_lines_change(self):
        up.update_winget(self.folder, "9.8.7", "2030-01-02", up.parse_sums(SUMS))
        changed = set()
        for old in up.WINGET.iterdir():
            before = old.read_text(encoding="utf-8").splitlines()
            after = (self.folder / old.name).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(before), len(after))
            changed |= {b.strip() for a, b in zip(before, after) if a != b}
        base = "https://github.com/7jrb/cladx-switcher/releases"
        self.assertEqual(changed, {
            "PackageVersion: 9.8.7",
            "ReleaseDate: 2030-01-02",
            f"InstallerUrl: {base}/download/v9.8.7/CladxSwitcher-Setup-9.8.7.exe",
            f"InstallerSha256: {SETUP_SHA}",
            f"ReleaseNotesUrl: {base}/tag/v9.8.7",
        })

    def test_a_release_without_a_setup_changes_nothing(self):
        before = {f.name: f.read_bytes() for f in self.folder.iterdir()}
        with self.assertRaises(SystemExit):
            up.update_winget(self.folder, "9.8.8", "2030-01-02", up.parse_sums(SUMS))
        self.assertEqual(before, {f.name: f.read_bytes() for f in self.folder.iterdir()})

    def test_a_missing_line_is_an_error(self):
        with self.assertRaises(SystemExit):
            up.replace_line("PackageName: x\n", "PackageVersion", "1")



class ScoopTests(unittest.TestCase):
    def test_only_version_link_and_sum_change(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(shutil.copy(up.SCOOP, temp))
            up.update_scoop(copy, "9.8.7", up.parse_sums(SUMS))
            new = json.loads(copy.read_text(encoding="utf-8"))
        expected = json.loads(up.SCOOP.read_text(encoding="utf-8"))
        expected["version"] = "9.8.7"
        expected["architecture"]["64bit"] = {
            "url": "https://github.com/7jrb/cladx-switcher/releases/download/v9.8.7/CladxSwitcher-9.8.7-win64.zip",
            "hash": "cd" * 32}
        self.assertEqual(new, expected)

    def test_accounts_and_settings_survive_an_update(self):
        sys.path.insert(0, str(ROOT / "app"))
        import install_core

        self.assertEqual(set(json.loads(up.SCOOP.read_text(encoding="utf-8"))["persist"]), set(install_core.KEEP))


if __name__ == "__main__":
    unittest.main()
