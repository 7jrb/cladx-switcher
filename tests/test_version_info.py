# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The Windows version resource the build puts in each .exe (packaging/version_info.py)."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec("PyInstaller"), "PyInstaller not installed")
class VersionInfoTests(unittest.TestCase):
    def test_numbers_and_strings(self):
        sys.path.insert(0, str(ROOT / "packaging"))
        from version_info import version_info

        info = version_info("1.0.5", "Cladx Switcher", "CladxSwitcher.exe")
        self.assertEqual(info.ffi.fileVersionMS, (1 << 16) | 0)
        self.assertEqual(info.ffi.fileVersionLS, (5 << 16) | 0)
        text = str(info)
        for needle in ("CompanyName", "7jrb", "ProductName", "Cladx Switcher", "1.0.5", "CladxSwitcher.exe"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
