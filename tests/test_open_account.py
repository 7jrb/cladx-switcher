# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""An account's Start menu shortcut and taskbar pin start a program that ships, and it opens that
account the way a click on its card does. Nothing here starts Claude or touches the real Start menu."""
from __future__ import annotations

import ctypes
import os
import re
import runpy
import sys
import tempfile
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import claude_hold  # noqa: E402
import engine  # noqa: E402
import open_account  # noqa: E402
import shell_link  # noqa: E402
import studio_core  # noqa: E402

NAMES = ("Work", "Work 2", "عميل خاص", "Dana's Shop", "--tray", "a & b %TEMP%", "sara.k@example.com")


def _argv(command_line: str) -> list[str]:
    """The command line as Windows splits it for the program."""
    split = ctypes.windll.shell32.CommandLineToArgvW
    split.argtypes, split.restype = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)], ctypes.POINTER(wintypes.LPWSTR)
    count = ctypes.c_int()
    parts = split(command_line, ctypes.byref(count))
    return [parts[i] for i in range(count.value)]


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.app = self.root / "Cladx Switcher"
        self.app.mkdir()
        for patch in (mock.patch.object(engine, "PROJECT_DIR", self.app),
                      mock.patch.object(engine, "PROFILES_DIR", self.app / "ClaudeProfiles"),
                      mock.patch.object(engine, "RUNTIME_DIR", self.app / "data"),
                      mock.patch.object(engine, "STATE_FILE", self.app / "data" / "state.json"),
                      mock.patch.object(engine, "LAUNCHER", self.app / "launcher.pyw"),
                      mock.patch.object(engine, "LAUNCHER_EXE", self.app / "launcher.exe"),
                      mock.patch.object(studio_core, "STUDIO_META_FILE", self.app / "data" / "studio_meta.json"),
                      mock.patch.object(studio_core.taskbar_tagger, "refresh_shell_icons"),
                      mock.patch.dict(os.environ, {"APPDATA": str(self.root / "Roaming")})):
            patch.start()
            self.addCleanup(patch.stop)
        for name in NAMES:
            (self.app / "ClaudeProfiles" / name).mkdir(parents=True)

    def built(self):
        """As the installed app: CladxSwitcher.exe and cladx.exe side by side, no launcher.exe."""
        for exe in ("CladxSwitcher.exe", "cladx.exe"):
            (self.app / exe).write_bytes(b"MZ")
        for patch in (mock.patch.object(sys, "frozen", True, create=True),
                      mock.patch.object(sys, "executable", str(self.app / "cladx.exe"))):
            patch.start()
            self.addCleanup(patch.stop)


class CommandTests(Sandbox):
    def test_every_name_reaches_the_program_as_it_is(self):
        for name in (*NAMES, 'say "hi"', "ends with \\"):
            argv = _argv(studio_core._relaunch_cmd_for_profile(name))
            self.assertEqual(argv[1:], [str(ROOT / "studio.pyw"), "--open-account", name])
            self.assertTrue(Path(argv[1]).is_file())                    # it is in the public source too
        self.built()
        for name in (*NAMES, 'say "hi"', "ends with \\"):
            argv = _argv(studio_core._relaunch_cmd_for_profile(name))
            self.assertEqual(argv, [str(self.app / "CladxSwitcher.exe"), "--open-account", name])

    def test_the_old_console_manager_keeps_its_launcher(self):
        target, args = engine._launcher_invocation("Work", app=engine.CODEX)
        self.assertEqual(args, f'"{engine.LAUNCHER}" --app=codex "Work"')
        self.built()
        engine.LAUNCHER_EXE.write_bytes(b"MZ")                          # its own build has no studio
        self.assertEqual(engine._launcher_invocation("Work", app=engine.CLAUDE),
                         (str(engine.LAUNCHER_EXE), '--app=claude "Work"'))

    def test_the_program_opens_the_account_and_loads_no_window(self):
        with mock.patch.object(sys, "argv", ["studio.pyw", "--open-account", "Work 2"]), \
                mock.patch.object(sys, "path", list(sys.path)), \
                mock.patch.dict(sys.modules, {"studio_ui": None}), \
                mock.patch.object(open_account, "main", return_value=0) as main:
            with self.assertRaises(SystemExit) as end:
                runpy.run_path(str(ROOT / "studio.pyw"), run_name="__main__")
        self.assertEqual(end.exception.code, 0)
        main.assert_called_once_with("Work 2")


class OpenTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.user32 = mock.MagicMock()
        self.user32.IsIconic.return_value = False
        self.windows = {studio_core.MAIN_KEY: [101], "Work": [202]}
        for patch in (mock.patch.object(studio_core, "_USER32", self.user32),
                      mock.patch.object(studio_core, "find_profile_windows", side_effect=lambda *_a: self.windows),
                      mock.patch.object(studio_core, "focus_hwnd", return_value=True),
                      mock.patch.object(studio_core, "_stamp_open_windows"),
                      mock.patch.object(studio_core, "_stamp_when_ready"),
                      mock.patch.object(studio_core, "sanitize_inherited_env"),
                      mock.patch.object(engine, "find_app_exe", return_value=Path("C:/c/claude.exe")),
                      mock.patch.object(engine, "execution_alias", return_value=None),
                      mock.patch.object(engine.detached, "spawn"),
                      mock.patch.object(open_account, "_say")):
            patch.start()
            self.addCleanup(patch.stop)

    def _minimized(self) -> list[int]:
        return [c.args[0] for c in self.user32.ShowWindow.call_args_list if c.args[1] == studio_core._SW_MINIMIZE]

    def test_an_open_account_comes_forward_and_the_others_are_minimized_as_on_its_card(self):
        self.assertEqual(open_account.main("work"), 0)                  # Windows finds the folder in any case
        studio_core.focus_hwnd.assert_called_once_with(202)
        self.assertEqual(self._minimized(), [101])
        engine.detached.spawn.assert_not_called()
        self.user32.ShowWindow.reset_mock()
        studio_core.set_studio_pref("auto_minimize_others", False)
        self.assertEqual(open_account.main("Work"), 0)
        self.assertEqual(self._minimized(), [])

    def test_a_closed_account_starts_as_a_program_of_its_own(self):
        self.assertEqual(open_account.main("عميل خاص"), 0)
        args = engine.detached.spawn.call_args.args[0]
        self.assertEqual(args[1], f"--user-data-dir={self.app / 'ClaudeProfiles' / 'عميل خاص'}")
        studio_core.sanitize_inherited_env.assert_called()
        studio_core._stamp_when_ready.assert_not_called()               # its icons would die with this process
        open_account._say.assert_not_called()

    def test_what_stops_it_is_said(self):
        self.assertEqual(open_account.main("Deleted"), 1)
        self.assertIn("Deleted", open_account._say.call_args.args[0])
        self.assertEqual(self._minimized(), [])
        self.assertFalse((self.app / "ClaudeProfiles" / "Deleted").exists())
        with mock.patch.object(claude_hold, "held", return_value=True):
            self.assertEqual(open_account.main("Dana's Shop"), 1)
        self.assertEqual(open_account._say.call_args.args[0], str(claude_hold.ClaudeUpdating()))
        with mock.patch.object(engine, "find_app_exe", return_value=None):
            self.assertEqual(open_account.main("Dana's Shop"), 1)
        self.assertEqual(open_account._say.call_args.args[0], str(engine.AppNotFound(engine.CLAUDE)))
        engine.detached.spawn.assert_not_called()


@unittest.skipUnless(os.name == "nt", "Windows shortcuts")
class ShortcutTests(Sandbox):
    def setUp(self):
        super().setUp()
        icon = self.app / "account.ico"
        icon.write_bytes(b"ico")
        os.utime(icon, (1000, 1000))                                    # older than every shortcut
        patch = mock.patch.object(studio_core, "ensure_profile_icon", return_value=icon)
        patch.start()
        self.addCleanup(patch.stop)
        self.built()
        self.want = (str(self.app / "CladxSwitcher.exe"), "--open-account Work")

    def _read(self, lnk: Path) -> tuple[str, str]:
        target, args = shell_link.read_shortcut(lnk)
        return str(Path(target).resolve()), args

    def _old(self, lnk: Path, name: str, target: Path | None = None) -> Path:
        return shell_link.write_shortcut(lnk, target or self.app / "launcher.exe", args=f'--app=claude "{name}"',
                                         workdir=self.app)

    def test_a_shortcut_is_read_back_as_written_even_when_its_target_is_gone(self):
        for args in ('--open-account "عميل خاص"', ""):
            lnk = shell_link.write_shortcut(self.root / "x.lnk", self.app / "gone.exe", args=args)
            self.assertEqual(self._read(lnk), (str(self.app / "gone.exe"), args))
        (self.root / "bad.lnk").write_bytes(b"not a shortcut")
        with self.assertRaises(OSError):
            shell_link.read_shortcut(self.root / "bad.lnk")

    def test_a_new_shortcut_starts_a_program_that_exists(self):
        lnk = studio_core.ensure_profile_shortcut("Work")
        self.assertEqual(self._read(lnk), self.want)
        with mock.patch.object(shell_link, "write_shortcut", side_effect=AssertionError("up to date")):
            self.assertEqual(studio_core.ensure_profile_shortcut("Work"), lnk)

    def test_shortcuts_and_pins_of_older_versions_are_repaired_once(self):
        menu, pins = studio_core.profile_shortcut_path("Work"), studio_core._taskbar_pins_dir()
        for folder in (menu, pins):
            self.assertIn(self.root, folder.parents)
        self._old(menu, "Work")
        self._old(studio_core.profile_shortcut_path("Deleted"), "Deleted")
        self._old(pins / "Claude — Work.lnk", "Work")
        self._old(pins / "Someone else's.lnk", "Work", target=self.root / "other" / "launcher.exe")
        shell_link.write_shortcut(pins / "Notepad.lnk", self.app / "cladx.exe", args="x")
        others = {p: p.read_bytes() for p in pins.glob("*.lnk") if "Work" not in p.name}
        self.assertEqual(studio_core.refresh_profile_shortcuts(), 2)
        self.assertEqual(self._read(menu), self.want)
        self.assertEqual(self._read(pins / "Claude — Work.lnk"), self.want)
        aumid = studio_core.taskbar_tagger.aumid_for_profile("Work").encode("utf-16-le")
        self.assertIn(aumid, (pins / "Claude — Work.lnk").read_bytes())  # still that account's button
        self.assertEqual({p: p.read_bytes() for p in others}, others)
        self.assertFalse(studio_core.profile_shortcut_path("Work 2").exists())   # nothing is added
        with mock.patch.object(shell_link, "write_shortcut", side_effect=AssertionError("done already")):
            self.assertEqual(studio_core.refresh_profile_shortcuts(), 0)

    def test_uninstall_removes_the_accounts_shortcuts(self):
        import install_core

        lnk = studio_core.ensure_profile_shortcut("Work")
        install_core.uninstall(self.app, keep_accounts=True, shortcuts_dir=lnk.parents[1], desktop=self.root / "desk",
                               unregister=False)
        self.assertFalse(lnk.exists())


class BuildTests(unittest.TestCase):
    def test_the_built_app_carries_the_module(self):
        spec = (ROOT / "packaging" / "cladx_switcher_spec.py").read_text(encoding="utf-8")
        self.assertIn('"open_account"', re.search(r"hidden = \[(.+?)\]", spec, re.S).group(1))


if __name__ == "__main__":
    unittest.main()
