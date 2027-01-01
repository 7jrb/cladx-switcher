# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The Update button: only this project's release files, only a Setup whose SHA-256 matches the
published sum, and a button that says what it is doing."""
from __future__ import annotations

import hashlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import self_update  # noqa: E402
import updates  # noqa: E402

REPO = "7jrb/cladx-switcher"
DL = f"https://github.com/{REPO}/releases/download/v9.9.9/"


def _api(**extra) -> dict:
    data = {"tag_name": "v9.9.9", "html_url": f"https://github.com/{REPO}/releases/tag/v9.9.9", "assets": [
        {"name": "CladxSwitcher-Setup-9.9.9.exe", "browser_download_url": DL + "CladxSwitcher-Setup-9.9.9.exe"},
        {"name": "CladxSwitcher-9.9.9-win64.zip", "browser_download_url": DL + "CladxSwitcher-9.9.9-win64.zip"},
        {"name": "SHA256SUMS.txt", "browser_download_url": DL + "SHA256SUMS.txt"},
    ]}
    data.update(extra)
    return data


class _Resp(io.BytesIO):
    def __init__(self, body: bytes, length: bool = True):
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body))} if length else {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ReleaseTests(unittest.TestCase):
    def test_finds_the_setup_and_its_sums(self):
        rel = self_update.parse_release(_api(), REPO)
        self.assertEqual((rel.tag, rel.version), ("v9.9.9", "9.9.9"))
        self.assertEqual(rel.setup_name, "CladxSwitcher-Setup-9.9.9.exe")
        self.assertTrue(rel.setup_url.endswith("/CladxSwitcher-Setup-9.9.9.exe"))
        self.assertTrue(rel.sums_url.endswith("/SHA256SUMS.txt"))

    def test_files_from_anywhere_else_are_ignored(self):
        data = _api(assets=[
            {"name": "CladxSwitcher-Setup-9.9.9.exe", "browser_download_url": "https://evil.example/CladxSwitcher-Setup-9.9.9.exe"},
            {"name": "SHA256SUMS.txt", "browser_download_url": "https://github.com/someone/else/releases/download/v1/SHA256SUMS.txt"},
        ])
        rel = self_update.parse_release(data, REPO)
        self.assertEqual((rel.setup_url, rel.sums_url), ("", ""))

    def test_drafts_and_prereleases_are_not_offered(self):
        self.assertIsNone(self_update.parse_release(_api(draft=True), REPO))
        self.assertIsNone(self_update.parse_release(_api(prerelease=True), REPO))
        self.assertIsNone(self_update.parse_release({}, REPO))

    def test_kept_between_starts(self):
        rel = self_update.parse_release(_api(), REPO)
        self.assertEqual(self_update.Release.from_pref(rel.to_pref()), rel)
        self.assertIsNone(self_update.Release.from_pref(None))
        self.assertIsNone(self_update.Release.from_pref({"tag": ""}))

    def test_from_source_it_never_replaces_itself(self):
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertFalse(self_update.can_self_update())


class RequiredTests(unittest.TestCase):
    """A release whose notes say "Minimum version: x" no longer lets an older installed app go on."""

    def _release(self, body, tag="v9.9.9"):
        return self_update.parse_release(_api(body=body, tag_name=tag), REPO)

    def test_the_line_in_the_notes(self):
        for body, want in (("Fixes.\r\n\r\nMinimum version: 9.9.0\r\n", "9.9.0"), ("**Minimum version: v9.9.0**", "9.9.0"),
                           ("No line", ""), (None, ""), ("The minimum version: 9.9.0 is old", "")):
            self.assertEqual(self._release(body).minimum, want, body)
        self.assertTrue(self._release("Minimum version: 9.9.0").required)
        self.assertFalse(self._release("Minimum version: 1.0.0").required)          # this app is newer than that
        self.assertFalse(self._release("").required)
        self.assertFalse(self._release("Minimum version: 99.0.0").required)         # a typo no update could cure

    def test_it_is_kept_between_starts_and_old_saved_ones_still_load(self):
        rel = self._release("Minimum version: 9.9.0")
        self.assertTrue(self_update.Release.from_pref(rel.to_pref()).required)
        old = rel.to_pref()
        old.pop("minimum")
        self.assertFalse(self_update.Release.from_pref(old).required)

    def _ask(self, rel, *, yes=True, frozen=True, **state):
        import studio_ui

        win = mock.Mock(_update_release=rel, _update_busy=None, _update_failed="", _quitting=False, _locked=False,
                        _update_waits=False)
        win.isVisible.return_value, win.isMinimized.return_value = True, False
        for name, value in state.items():
            if callable(getattr(studio_ui.StudioWindow, name, None)):
                getattr(win, name).return_value = value
            else:
                setattr(win, name, value)
        box, button = mock.Mock(), mock.Mock()
        box.addButton.return_value = button
        box.clickedButton.return_value = button if yes else None
        app = mock.Mock()
        app.activeModalWidget.return_value = app.activePopupWidget.return_value = None
        with mock.patch.object(studio_ui, "build_brand_box", return_value=box) as built, \
                mock.patch.object(studio_ui.motion_fx, "run_dialog"), mock.patch.object(studio_ui, "QApplication", app), \
                mock.patch.object(studio_ui.QTimer, "singleShot") as later, \
                mock.patch.object(self_update, "can_self_update", return_value=frozen):
            studio_ui.StudioWindow._require_update(win)
        return win, built.called, later.called

    def test_update_or_quit(self):
        rel = self._release("Minimum version: 9.9.0")
        win, asked, _ = self._ask(rel)
        self.assertTrue(asked)
        win.start_update.assert_called_once()
        win._quit_app.assert_not_called()
        win, _, _ = self._ask(rel, yes=False)
        win.start_update.assert_not_called()
        win._quit_app.assert_called_once()

    def test_when_it_does_not_ask(self):
        rel = self._release("Minimum version: 9.9.0")
        for state in ({"frozen": False}, {"isVisible": False}, {"_update_busy": 0.5}, {"_update_failed": "v9.9.9"}, {"_quitting": True}):
            win, asked, _ = self._ask(rel, **state)
            self.assertFalse(asked, state)
            win._quit_app.assert_not_called()
        self.assertFalse(self._ask(self._release(""))[1])

    def test_it_waits_while_minimized_or_locked(self):
        for state in ({"isMinimized": True}, {"_locked": True}):
            _, asked, later = self._ask(self._release("Minimum version: 9.9.0"), **state)
            self.assertEqual((asked, later), (False, True))


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()) / "update"
        self.rel = self_update.parse_release(_api(), REPO)
        self.setup = b"MZ" + os.urandom(200_000)

    def _opener(self, sums: str, body: bytes | None = None):
        def opener(url, timeout):
            if url.endswith("SHA256SUMS.txt"):
                return _Resp(sums.encode())
            return _Resp(self.setup if body is None else body)
        return opener

    def _sums(self, data: bytes) -> str:
        return (f"{hashlib.sha256(data).hexdigest().upper()}  CladxSwitcher-Setup-9.9.9.exe\n"
                f"{'0' * 64}  CladxSwitcher-9.9.9-win64.zip\n")

    def test_a_matching_setup_is_kept(self):
        steps = []
        path = self_update.download(self.rel, steps.append, self.folder, self._opener(self._sums(self.setup)))
        self.assertEqual(path.read_bytes(), self.setup)
        self.assertEqual(path.name, "CladxSwitcher-Setup-9.9.9.exe")
        self.assertEqual(steps[-1], 1.0)
        self.assertEqual(steps, sorted(steps))
        self.assertEqual([p.name for p in self.folder.iterdir()], [path.name])        # no .part left

    def test_a_changed_setup_is_deleted_and_never_run(self):
        sums = self._sums(b"something else")
        with self.assertRaises(self_update.UpdateError):
            self_update.download(self.rel, lambda f: None, self.folder, self._opener(sums))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_no_published_sum_means_no_download(self):
        with self.assertRaises(self_update.UpdateError):
            self_update.download(self.rel, lambda f: None, self.folder, self._opener("nothing here\n"))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_broken_connection_leaves_nothing(self):
        def opener(url, timeout):
            if url.endswith("SHA256SUMS.txt"):
                return _Resp(self._sums(self.setup).encode())
            raise OSError("connection reset")
        with self.assertRaises(self_update.UpdateError):
            self_update.download(self.rel, lambda f: None, self.folder, opener)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_release_without_a_setup_is_refused(self):
        bare = self_update.Release("v9.9.9", "https://github.com/x")
        with self.assertRaises(self_update.UpdateError):
            self_update.download(bare, lambda f: None, self.folder, self._opener(""))

    def test_sums_file_formats(self):
        digest = "ab" * 32
        self.assertEqual(self_update.expected_sum(f"{digest} *CladxSwitcher-Setup-1.exe", "CladxSwitcher-Setup-1.exe"), digest)
        self.assertEqual(self_update.expected_sum(f"{digest}  other.exe", "CladxSwitcher-Setup-1.exe"), "")
        self.assertEqual(self_update.expected_sum("nothex  CladxSwitcher-Setup-1.exe", "CladxSwitcher-Setup-1.exe"), "")


class UpdateButtonTests(unittest.TestCase):
    def _label(self, release, busy):
        import studio_ui

        return studio_ui.StudioWindow.update_label(SimpleNamespace(_update_release=release, _update_busy=busy))

    def test_label_follows_the_download(self):
        rel = self_update.parse_release(_api(), REPO)
        self.assertEqual(self._label(None, None), "")
        self.assertIn("9.9.9", self._label(rel, None))
        self.assertIn("42", self._label(rel, 0.42))
        self.assertNotIn("%", self._label(rel, 1.0))

    def test_an_installed_version_is_forgotten_at_start(self):
        import studio_core
        import studio_ui

        old = self_update.Release("v1.0.0", "https://github.com/x").to_pref()
        prefs = {"update_release": old}
        win = SimpleNamespace(_set_update=mock.Mock())
        with mock.patch.object(studio_core, "get_studio_pref", side_effect=lambda k, d=None: prefs.get(k, d)), \
             mock.patch.object(studio_core, "set_studio_pref", side_effect=prefs.__setitem__), \
             mock.patch.object(self_update, "cleanup"):
            studio_ui.StudioWindow._restore_update(win)
        win._set_update.assert_not_called()
        self.assertIsNone(prefs["update_release"])

    def test_a_waiting_version_shows_the_button_at_start(self):
        import studio_core
        import studio_ui

        newer = self_update.Release("v99.0.0", "https://github.com/x").to_pref()
        win = SimpleNamespace(_set_update=mock.Mock())
        with mock.patch.object(studio_core, "get_studio_pref", return_value=newer):
            studio_ui.StudioWindow._restore_update(win)
        self.assertEqual(win._set_update.call_args[0][0].tag, "v99.0.0")
        self.assertTrue(updates.is_newer("v99.0.0"))


if __name__ == "__main__":
    unittest.main()
