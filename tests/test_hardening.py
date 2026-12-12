# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Tests for the 2026-12 hardening: cladx's inherited environment and e-mail-free output, the taskbar
stamping prototypes shared by threads, the honest User-Agent and the slower usage polling."""
from __future__ import annotations

import ctypes
import io
import os
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT))

import engine
import studio_core
import taskbar_tagger
import usage


def snap(key: str, five: float | None = None, *, main: bool = False, running: bool = True,
         folder: Path | None = None) -> studio_core.AccountSnapshot:
    rows = [("5h", five, "")] if five is not None else []
    return studio_core.AccountSnapshot(key=key, display_name=key, is_main=main, profile_dir=folder,
                                       userdata_dir=folder, color_hex="#C2410C", running=running,
                                       signed_in=True, rows=rows, plan="Pro")


class HideEmailTests(unittest.TestCase):
    def test_addresses_are_cut_to_their_name(self):
        hide = studio_core.hide_emails
        self.assertEqual(hide("first.last+7@example.com"), "first.last+7@…")
        self.assertEqual(hide('"key": "a@b.co", "name": "c@d.example.org"'), '"key": "a@…", "name": "c@…"')
        self.assertEqual(hide("node_modules/@anthropic-ai/claude-code"), "node_modules/@anthropic-ai/claude-code")
        self.assertEqual(hide("Meridian"), "Meridian")

    def test_an_account_answers_to_the_name_cladx_printed(self):
        with mock.patch.object(studio_core, "get_profile_alias", return_value=""):
            names = studio_core.account_names(snap("someone@example.com"))
        self.assertIn("someone@…", names)
        self.assertIn("someone@example.com", names)


class CladxTests(unittest.TestCase):
    def _cladx(self, *argv: str, snaps: list) -> tuple[int, str, mock.MagicMock]:
        import cladx

        buf = io.StringIO()
        with redirect_stdout(buf), \
                mock.patch.object(cladx, "_accounts", return_value=snaps), \
                mock.patch.object(studio_core, "get_profile_alias", return_value=""), \
                mock.patch.object(studio_core, "sanitize_inherited_env") as clean, \
                mock.patch.object(studio_core, "enable_shared_usage_cache"):
            code = cladx.main(list(argv))
            self.assertIs(sys.stdout, buf)                  # the e-mail filter is taken off again
        return code, buf.getvalue(), clean

    def test_output_holds_no_email_address(self):
        snaps = [snap("Main", 20, main=True), snap("someone@example.com", 10)]
        for argv in (("list", "--json"), ("list",), ("best", "--json"), ("best",)):
            code, out, _ = self._cladx(*argv, snaps=snaps)
            self.assertEqual(code, 0)
            self.assertIn("someone@…", out, argv)
            self.assertNotIn("example.com", out, argv)

    def test_switch_takes_the_name_cladx_printed(self):
        import cladx

        snaps = [snap("Main", 20, main=True), snap("someone@example.com", 10)]
        with mock.patch.object(studio_core, "get_profile_alias", return_value=""):
            self.assertIs(cladx._pick_account(snaps, "someone@…"), snaps[1])

    def test_the_inherited_session_environment_is_dropped_first(self):
        _, _, clean = self._cladx("list", snaps=[snap("Main", 20, main=True)])
        clean.assert_called_once_with()


@unittest.skipUnless(os.name == "nt", "Win32 only")
class TaskbarStampTests(unittest.TestCase):
    def test_prototypes_are_set_once_on_the_modules_own_dll_handles(self):
        api = taskbar_tagger._win_api()
        self.assertIs(api, taskbar_tagger._win_api())
        self.assertIsNot(api.user32, ctypes.windll.user32)    # other modules' calls are left alone
        self.assertIsNotNone(api.gdi32.DeleteObject.argtypes)  # 64-bit handles stay whole

    def test_icon_cleanup_from_many_threads_at_once(self):
        """Several accounts open together: their windows were stamped in parallel and threads broke
        each other's ctypes prototypes ("expected LP_ICONINFO instance ...")."""
        from ctypes import wintypes as w

        box: dict = {}
        ready = threading.Event()

        def owner() -> None:                          # a window with an icon and a message loop
            u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
            u.CreateWindowExW.restype = w.HWND
            u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                                          ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
            u.LoadIconW.restype = w.HICON
            u.LoadIconW.argtypes = [w.HINSTANCE, w.LPVOID]
            u.SendMessageW.restype = w.LPARAM
            u.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
            u.GetMessageW.restype = w.BOOL
            u.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
            u.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
            u.DestroyWindow.argtypes = [w.HWND]
            hwnd = u.CreateWindowExW(0, "STATIC", "cladx-test", 0, 0, 0, 10, 10, None, None, None, None)
            if hwnd:
                icon = u.LoadIconW(None, ctypes.c_void_p(32512))          # IDI_APPLICATION
                for kind in (0, 1):
                    u.SendMessageW(hwnd, 0x80, kind, icon)                # WM_SETICON
            box["hwnd"], box["tid"] = hwnd, k.GetCurrentThreadId()
            ready.set()
            msg = w.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u.DispatchMessageW(ctypes.byref(msg))
            if hwnd:
                u.DestroyWindow(hwnd)

        loop = threading.Thread(target=owner, daemon=True)
        loop.start()
        self.assertTrue(ready.wait(10))
        try:
            hwnd = box["hwnd"]
            if not hwnd:
                self.skipTest("no desktop to create a window on")
            api = taskbar_tagger._win_api()
            self.assertTrue(api.user32.SendMessageW(hwnd, 0x7F, 1, 0))   # the window has an icon to read
            errors: list[BaseException] = []

            def stamp() -> None:
                try:
                    for _ in range(40):
                        taskbar_tagger._clear_dead_icons(hwnd)
                except BaseException as exc:          # noqa: BLE001 - any error fails the test
                    errors.append(exc)

            workers = [threading.Thread(target=stamp, daemon=True) for _ in range(8)]
            for t in workers:
                t.start()
            for t in workers:
                t.join(30)
            self.assertEqual(errors, [])
            self.assertFalse(any(t.is_alive() for t in workers))
        finally:
            ctypes.WinDLL("user32").PostThreadMessageW(box.get("tid", 0), 0x0012, 0, 0)   # WM_QUIT
            loop.join(10)


class HonestRequestTests(unittest.TestCase):
    def test_requests_name_the_tool_not_a_browser(self):
        self.assertTrue(usage._UA.startswith("CladxSwitcher/"))
        self.assertNotIn("Mozilla", usage._UA)

    def test_the_browser_clearance_cookie_is_not_passed_on(self):
        with mock.patch.object(usage, "_read_session", return_value=("live", "S", "CF")), \
                mock.patch.object(usage, "_cookie_file_id", return_value=None):
            self.assertEqual(usage._session_header(Path("x")), ("sessionKey=S", "live"))

    def test_claude_ai_request_headers(self):
        seen: dict = {}

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def read(self):
                return b"[]"

        def fake_urlopen(req, timeout=0):
            seen.update(req.header_items())
            return Reply()

        with mock.patch.object(usage.urllib.request, "urlopen", side_effect=fake_urlopen):
            usage._api_get("https://claude.ai/api/organizations", "sessionKey=S")
        self.assertEqual(seen.get("User-agent"), usage._UA)
        self.assertEqual(seen.get("Cookie"), "sessionKey=S")
        self.assertNotIn("Referer", seen)


class UsagePaceTests(unittest.TestCase):
    def setUp(self) -> None:
        for memo in (studio_core._LAST_OAUTH_FETCH, studio_core._OAUTH_BACKOFF, studio_core._OAUTH_EMAIL):
            memo.clear()
            self.addCleanup(memo.clear)
        patch = mock.patch.object(studio_core, "_SHARED_CACHE", None)    # this process only
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_reading_is_reused_for_as_long_as_asked(self):
        calls = []
        ok = {"five_hour": {"utilization": 10, "resets_at": ""}}

        def fake_get(url, token, timeout=10.0):
            calls.append(url)
            return ({"account": {"email": "a@x"}}, 200) if url == studio_core._OAUTH_PROFILE_URL else (ok, 200)

        with mock.patch.object(studio_core, "read_oauth_token", return_value="tok"), \
                mock.patch.object(studio_core, "_oauth_get_json", side_effect=fake_get), \
                mock.patch.object(studio_core.time, "monotonic", side_effect=[1000.0, 1600.0, 1600.0]):
            studio_core.fetch_oauth_usage(Path("acct"))                          # profile + usage
            studio_core.fetch_oauth_usage(Path("acct"), reuse_seconds=1800.0)    # 10 min later: reused
            studio_core.fetch_oauth_usage(Path("acct"))                          # an open account asks again
        self.assertEqual(calls.count(studio_core._OAUTH_USAGE_URL), 2)

    def test_closed_accounts_are_read_at_most_every_half_hour(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name in ("Main", "Work", "Home"):
            (root / name).mkdir()
        asked: dict[str, float] = {}

        def fake_fetch(userdata_dir, *, bypass_cooldown=False, reuse_seconds=0.0):
            asked[Path(userdata_dir).name] = reuse_seconds
            return True, "", [("5h", 1.0, "")], ""

        with mock.patch.object(studio_core, "map_running_profiles", return_value=({"Work": [7]}, [], {})), \
                mock.patch.object(studio_core, "find_profile_windows", return_value={}), \
                mock.patch.object(engine, "default_slot_dir", return_value=root / "Main"), \
                mock.patch.object(engine, "list_profiles", return_value=[root / "Work", root / "Home"]), \
                mock.patch.object(engine, "claude_profile_userdata", side_effect=lambda p: p), \
                mock.patch.object(studio_core, "detect_signed_in_hint", return_value=True), \
                mock.patch.object(studio_core, "login_expiry", return_value=0.0), \
                mock.patch.object(studio_core, "_apply_saved_labels"), \
                mock.patch.object(studio_core, "_remember_plans"), \
                mock.patch.object(studio_core, "get_profile_alias", return_value=""), \
                mock.patch.object(studio_core, "get_profile_color", return_value="#000000"), \
                mock.patch.object(studio_core, "fetch_oauth_usage", side_effect=fake_fetch):
            studio_core.list_account_snapshots(fetch_usage=True)
        closed = studio_core.CLOSED_ACCOUNT_REUSE_SECONDS
        self.assertEqual(asked, {"Main": closed, "Work": 0.0, "Home": closed})
        self.assertEqual(closed, 1800.0)

    def test_a_saved_three_minute_interval_becomes_the_new_default(self):
        import studio_dialogs

        with mock.patch.object(studio_core, "get_studio_pref", return_value=3):
            self.assertEqual(studio_dialogs.usage_interval_min(), 10)
        self.assertNotIn(3, studio_dialogs.USAGE_INTERVALS_MIN)


if __name__ == "__main__":
    unittest.main()
