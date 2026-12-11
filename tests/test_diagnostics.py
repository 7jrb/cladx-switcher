# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The problem report: nothing personal in it, and it leaves the PC only on the owner's click."""
from __future__ import annotations

import json
import os
import sys
import unittest
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import diagnostics  # noqa: E402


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
