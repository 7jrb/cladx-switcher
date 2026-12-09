# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Install / update / uninstall logic (install_core) on throwaway folders: no registry, no real
Start menu, no running processes."""
from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import install_core  # noqa: E402


def _payload(folder: Path, version: str, extra: dict[str, str] | None = None) -> Path:
    files = {"CladxSwitcher.exe": "app " + version, "cladx.exe": "cli",
             "_internal/base.dll": "dll " + version, "_internal/qml/Main.qml": "qml",
             "data/should_not_ship.json": "x"}
    files.update(extra or {})
    zpath = folder / f"CladxSwitcher-{version}-win64.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        for rel, text in files.items():
            zf.writestr(f"CladxSwitcher/{rel}", text)
    return zpath


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.target = self.tmp / "Cladx Switcher"
        self.menu = self.tmp / "menu"
        patch = mock.patch.object(install_core, "running_pids", return_value=[])
        patch.start()
        self.addCleanup(patch.stop)
        self.shortcuts = []
        sc = mock.patch.object(install_core, "write_shortcut",
                               side_effect=lambda lnk, *a: self.shortcuts.append(lnk) or lnk)
        sc.start()
        self.addCleanup(sc.stop)

    def _plan(self, version, **kw):
        return install_core.Plan(_payload(self.tmp, version, kw.pop("extra", None)), self.target, version,
                                 register=False, shortcuts_dir=self.menu, desktop_dir=self.tmp / "desk", **kw)

    def test_fresh_install_copies_files_and_reports_progress(self):
        steps = []
        exe = install_core.install(self._plan("1.0.0"), lambda f, s: steps.append(f))
        self.assertEqual(exe.read_text(), "app 1.0.0")
        self.assertTrue((self.target / "_internal" / "qml" / "Main.qml").is_file())
        self.assertFalse((self.target / "data").exists())              # never ships state
        self.assertEqual(steps, sorted(steps))
        self.assertEqual(steps[-1], 1.0)
        self.assertEqual(self.shortcuts, [self.menu / "Cladx Switcher.lnk"])

    def test_update_keeps_accounts_and_settings_and_drops_old_program_files(self):
        install_core.install(self._plan("1.0.0", extra={"_internal/old_only.dll": "old"}))
        (self.target / "data").mkdir()
        (self.target / "data" / "studio_meta.json").write_text("settings")
        (self.target / "ClaudeProfiles" / "acc").mkdir(parents=True)
        (self.target / "ClaudeProfiles" / "acc" / "Cookies").write_text("signed in")
        install_core.install(self._plan("1.1.0", desktop=True))
        self.assertEqual((self.target / "CladxSwitcher.exe").read_text(), "app 1.1.0")
        self.assertFalse((self.target / "_internal" / "old_only.dll").exists())
        self.assertEqual((self.target / "data" / "studio_meta.json").read_text(), "settings")
        self.assertEqual((self.target / "ClaudeProfiles" / "acc" / "Cookies").read_text(), "signed in")
        self.assertIn(self.tmp / "desk" / "Cladx Switcher.lnk", self.shortcuts)

    def test_incomplete_package_is_refused(self):
        zpath = self.tmp / "CladxSwitcher-9-win64.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("CladxSwitcher/readme.txt", "no exe")
        plan = install_core.Plan(zpath, self.target, "9", register=False, shortcuts_dir=self.menu)
        with self.assertRaises(RuntimeError):
            install_core.install(plan)

    def test_paths_cannot_escape_the_install_folder(self):
        zpath = _payload(self.tmp, "1.0.0", {"../../evil.txt": "x"})
        install_core.install(install_core.Plan(zpath, self.target, "1.0.0", register=False,
                                               shortcuts_dir=self.menu))
        self.assertFalse((self.tmp / "evil.txt").exists())

    def test_uninstall_can_keep_or_remove_accounts(self):
        for keep in (True, False):
            install_core.install(self._plan("1.0.0"))
            (self.target / "ClaudeProfiles").mkdir(exist_ok=True)
            (self.target / "data").mkdir(exist_ok=True)
            (self.menu / "Cladx Switcher.lnk").parent.mkdir(parents=True, exist_ok=True)
            (self.menu / "Cladx Switcher.lnk").write_text("lnk")
            left = install_core.uninstall(self.target, keep_accounts=keep, shortcuts_dir=self.menu,
                                          desktop=self.tmp / "desk", unregister=False)
            self.assertEqual(left, [])
            self.assertFalse((self.menu / "Cladx Switcher.lnk").exists())
            self.assertFalse((self.target / "CladxSwitcher.exe").exists())
            self.assertEqual((self.target / "ClaudeProfiles").exists(), keep)
            self.assertEqual((self.target / "data").exists(), keep)



class CloseBeforeDeleteTests(unittest.TestCase):
    def test_every_open_isolated_account_is_closed_and_main_never(self):
        import engine
        import studio_core

        running = {"PRO": [11], "MAX": [12], "idle": [], studio_core.MAIN_KEY: [13]}
        with (mock.patch.object(engine, "running_profiles", return_value=running),
              mock.patch.object(engine, "set_app"),
              mock.patch.object(studio_core, "close_account", side_effect=[RuntimeError("stuck"), 1]) as close):
            closed = studio_core.close_isolated_accounts()
        self.assertEqual([c.args[0] for c in close.call_args_list], ["PRO", "MAX"])
        self.assertEqual(closed, ["MAX"])                    # PRO failed, MAX still got closed


class KnownFolderTests(unittest.TestCase):
    """Setup crashed on start ("Known folder not found") on a PC without %LOCALAPPDATA%\\Programs."""

    def test_install_dir_falls_back_when_windows_has_no_answer(self):
        def missing(guid):
            if guid.startswith("F1B32785"):                       # LocalAppData still answers
                return Path(r"C:\Users\x\AppData\Local")
            raise OSError("Known folder not found")
        with mock.patch.object(install_core, "_known_folder", side_effect=missing):
            self.assertEqual(install_core.default_install_dir(),
                             Path(r"C:\Users\x\AppData\Local\Programs\Cladx Switcher"))

    def test_every_folder_has_a_path_even_with_nothing_from_windows(self):
        with mock.patch.object(install_core, "_known_folder", side_effect=OSError("no")), \
             mock.patch.dict("os.environ", {"LOCALAPPDATA": r"C:\L", "APPDATA": r"C:\R"}):
            self.assertEqual(install_core.default_install_dir(), Path(r"C:\L\Programs\Cladx Switcher"))
            self.assertEqual(install_core.start_menu_dir(), Path(r"C:\R\Microsoft\Windows\Start Menu\Programs"))
            self.assertEqual(install_core.desktop_dir().name, "Desktop")

    def test_known_folder_asks_windows_not_to_verify_the_folder(self):
        self.assertEqual(install_core.KF_FLAG_DONT_VERIFY, 0x4000)
        self.assertTrue(install_core._known_folder("5CD7AEE2-2219-4A67-B85D-6C9CE15660CB").is_absolute())


if __name__ == "__main__":
    unittest.main()
