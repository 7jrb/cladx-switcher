# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The problem report: nothing personal in it, and it leaves the PC only on the owner's click."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
import unittest
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import diagnostics  # noqa: E402
import engine  # noqa: E402
import studio_core  # noqa: E402


class _Resp:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class ReportTests(unittest.TestCase):
    def test_nothing_names_the_person(self):
        home = str(Path.home())
        text = diagnostics.clean(f"{home}\\AppData\\x C:\\Users\\Someone\\y sara.k@example.com "
                                 "D:\\Apps\\ClaudeProfiles\\Sara Work\\Cache sessionKey=sk-ant-sid01-abcdefgh;")
        for leaked in (home, "Someone", "sara.k@example.com", "Sara Work", "sk-ant-sid01"):
            self.assertNotIn(leaked, text)
        self.assertIn("sara.k@…", text)

    def test_the_report_says_what_is_installed_and_what_failed(self):
        with mock.patch.object(diagnostics, "_accounts", return_value="accounts: 2"), \
                mock.patch.object(diagnostics, "_log_tail", return_value=["last line"]):
            text = diagnostics.report(error="[WinError 5] Access is denied", where="Add account")
        for part in ("Cladx Switcher", "Windows", "Claude:", "claude-desktop.exe", "error: [WinError 5]", "last line"):
            self.assertIn(part, text)


class PathAndNameTests(unittest.TestCase):
    """However a path or an account's name is written, the report holds neither."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "Sam O'Neil محمد"          # not under Users: only its own rule finds it
        self.app = self.home / "Programs" / "CladxSwitcher"
        for patch in (mock.patch.object(Path, "home", return_value=self.home),
                      mock.patch.object(engine, "PROJECT_DIR", self.app),
                      mock.patch.object(studio_core, "STUDIO_META_FILE", self.app / "studio_meta.json")):
            patch.start()
            self.addCleanup(patch.stop)
        for folder in ("ClaudeProfiles/Nora Client", "ClaudeProfiles/Dana's Shop", "ClaudeProfiles/عميل خاص",
                       "ClaudeProfiles/Work", "ClaudeProfiles/7", "CodexProfiles/Rami GPT"):
            (self.app / folder).mkdir(parents=True)
        studio_core.set_profile_alias("Work", "Blue Door Studio")

    def assertClean(self, text: str) -> str:
        out = diagnostics.clean(text)
        low = out.casefold()
        for leaked in ("sam o", "neil", "محمد", "u0645", "nora", "dana", "shop", "عميل", "u0639", "rami", "blue door"):
            self.assertNotIn(leaked, low, text)
        return out

    def test_an_error_that_quotes_its_path(self):
        for account, tail in (("Nora Client", "Local State"), ("Dana's Shop", "config.json"), ("عميل خاص", "x")):
            path = self.app / "ClaudeProfiles" / account / tail
            for error in (PermissionError(13, "Permission denied", str(path)),
                          FileNotFoundError(2, "No such file", "\\\\?\\" + str(path)),
                          PermissionError(13, "Access is denied", str(path.parent), 5, str(path)),
                          FileNotFoundError(2, "No such file", str(path.parent))):
                for text in (str(error), repr(str(error))):
                    out = self.assertClean(f"PermissionError: {text}")
                    self.assertIn("<app folder>\\ClaudeProfiles\\…", out)
        out = self.assertClean(str(OSError(22, "Bad", str(self.app / "CodexProfiles" / "Rami GPT" / ".codex" / "a.db"))))
        self.assertIn(r"<app folder>\CodexProfiles\…\.codex\a.db", out)     # what failed can still be read

    def test_the_same_path_in_any_case_and_with_any_separator(self):
        path = str(self.app / "ClaudeProfiles" / "Nora Client" / "Local State")
        for text in (path, path.lower(), path.upper(), path.replace("\\", "/"),
                     "\\\\?\\" + path, "//?/" + path.replace("\\", "/"), path.replace("\\", "\\\\"),
                     ascii(path), f"File {path!r}, line 5"):
            self.assertClean(text)

    def test_another_windows_user_in_any_form(self):
        for text in (r"C:\Users\Someone\x", r"'C:\\Users\\Someone\\x'", "c:/users/Someone/x", r"\\?\C:\USERS\Someone\x",
                     r"'\\\\?\\C:\\Users\\Someone'", r"C:\Users\Someone D'Arc\x"):
            out = diagnostics.clean(text)
            self.assertNotIn("Someone", out, text)
            self.assertNotIn("Arc", out, text)

    def test_a_whole_traceback(self):
        try:
            open(self.app / "ClaudeProfiles" / "Nora Client" / "missing" / "Local State")
        except OSError:
            text = traceback.format_exc().replace(__file__, "test_diagnostics.py")   # wherever this copy is kept
        out = self.assertClean(text)
        self.assertIn(r"<app folder>\ClaudeProfiles\…\missing\Local State", out)
        self.assertIn("in test_a_whole_traceback", out)              # where it happened is still there
        self.assertIn("FileNotFoundError: [Errno 2]", out)

    def test_a_name_anywhere_in_the_text(self):
        for text in ("could not move to Nora Client: busy", "«Blue Door Studio» مفتوح", "Claude - Dana's Shop.lnk",
                     r"data\icons\Nora_Client.1a2b.ico", "account=nora client", "'عميل خاص'", r"icons\\u0639\u0645\u064a\u0644 "
                     r"\u062e\u0627\u0635"):
            self.assertIn("<account>", self.assertClean(text), text)

    def test_a_name_with_an_apostrophe_that_ends_a_quoted_path(self):
        self.assertEqual(self.assertClean(r"open 'ClaudeProfiles\Dana's Shop'"), r"open 'ClaudeProfiles\…'")

    def test_the_folder_claude_code_names_after_a_project(self):
        for text in (r"C:\Users\Someone\.claude\projects\C--Users-Someone-Desktop-Secret-plan\1a.jsonl",
                     r"'C:\\Users\\Someone\\.claude\\projects\\C--Users-Someone\\1a.jsonl'"):
            out = diagnostics.clean(text)
            self.assertNotIn("Someone", out)
            self.assertNotIn("Secret", out)
            self.assertIn(r".claude\projects\…\1a.jsonl", out)

    def test_a_report_stays_readable(self):
        (self.app / "ClaudeProfiles" / "at").mkdir()
        (self.app / "ClaudeProfiles" / "Claude").mkdir()
        text = ("Cladx Switcher 1.0.22 (from source)\nWindows 11.0 build 26100 (AMD64)\nPython 3.12.7\n"
                "Claude: 1.7196.0 at C:\\Program Files\\WindowsApps\\Claude_1.7\\app\\claude.exe\n"
                "error: work() took 7 arguments at 0x7ff700000007\n  networking.Worker, line 7")
        self.assertEqual(diagnostics.clean(text), text)
        self.assertEqual(diagnostics.clean("Work is busy"), "<account> is busy")


class SendTests(unittest.TestCase):
    def setUp(self):
        diagnostics._sent.clear()
        self.addCleanup(diagnostics._sent.clear)

    def _send(self, text="Cladx Switcher 1.0.11\nWindows 10\nClaude: 19\nerror: [WinError 5] @everyone"):
        seen = {}

        def opener(req, timeout):
            seen["req"] = req
            return _Resp()

        self.assertTrue(diagnostics.send(text, opener=opener))
        return seen["req"]

    def test_a_summary_and_the_whole_report_as_a_file_with_no_mentions(self):
        req = self._send()
        self.assertTrue(req.full_url.startswith("https://discord.com/api/webhooks/"))
        self.assertIn("CladxSwitcher/", req.get_header("User-agent"))           # it names itself
        msg = BytesParser(policy=email_policy).parsebytes(
            b"Content-Type: " + req.get_header("Content-type").encode() + b"\r\n\r\n" + req.data)
        parts = {p.get_param("name", header="content-disposition"): p for p in msg.iter_parts()}
        payload = json.loads(parts["payload_json"].get_content())
        self.assertEqual(payload["allowed_mentions"], {"parse": []})            # @everyone pings nobody
        self.assertIn("WinError 5", payload["content"])
        self.assertIn("Claude: 19", parts["files[0]"].get_content())

    def test_only_a_few_sends_per_run(self):
        for _ in range(diagnostics.SEND_LIMIT):
            self._send()
        self.assertFalse(diagnostics.can_send())
        self.assertFalse(diagnostics.send("x", opener=lambda *a, **k: _Resp()))

    def test_a_failed_send_says_so(self):
        def down(req, timeout):
            raise OSError("no network")

        self.assertFalse(diagnostics.send("x", opener=down))


if __name__ == "__main__":
    unittest.main()
