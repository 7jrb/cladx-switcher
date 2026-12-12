# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""A moved session goes on with the model and effort it was running on.

Claude Desktop builds its own entry when it opens a session from a link: the model from the last
reply, and no effort at all (that account's default then). It reads entries only when it starts,
so the values are written while that window is closed."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import studio_core  # noqa: E402

CLI = "11111111-2222-3333-4444-555555555555"


class MoveSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "src" / "local_abc.json"
        self.src.parent.mkdir()
        self.dest = self.root / "dest"
        self.dest.mkdir()
        self.jsonl = self.root / f"{CLI}.jsonl"
        for p in (mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "studio_meta.json"),
                  mock.patch.object(studio_core, "_account_session_dirs", return_value=[self.dest]),
                  mock.patch.object(studio_core, "_resolve_target_session_dir",
                                    return_value=("acct", "org", self.dest)),
                  mock.patch.object(studio_core, "find_cli_jsonl_path", return_value=self.jsonl)):
            p.start()
            self.addCleanup(p.stop)

    def _source(self, **entry) -> studio_core.CodeSessionEntry:
        base = {"sessionId": "local_abc", "cliSessionId": CLI, "title": "t", "cwd": "D:\\proj",
                "remoteMcpServersConfig": [{"x": 1}], "isArchived": True}
        base.update(entry)
        self.src.write_text(json.dumps(base), encoding="utf-8")
        return studio_core.CodeSessionEntry(
            source_key="Work", source_name="Work", account_uuid="a", org_uuid="o", filename=self.src.name,
            file_path=self.src, cli_session_id=CLI, title="t", cwd="D:\\proj", last_activity="")

    def _reply(self, model: str, effort: str) -> None:
        recs = [{"type": "user", "message": {"role": "user", "content": "hi"}},
                {"type": "assistant", "requestedModel": model, "effort": effort,
                 "message": {"role": "assistant", "model": model, "content": []}},
                {"type": "last-prompt", "lastPrompt": "hi"}]
        self.jsonl.write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")

    def _dest(self) -> dict:
        return json.loads((self.dest / f"local_{CLI}.json").read_text(encoding="utf-8"))

    def test_the_pick_in_its_window_wins_then_its_last_reply(self):
        self._reply("claude-opus-5-5", "high")
        self.assertEqual(studio_core.session_settings(self._source(model="claude-opus-5", effort="xhigh")),
                         ("claude-opus-5", "xhigh"))
        self.assertEqual(studio_core.session_settings(self._source(model="claude-opus-5")),
                         ("claude-opus-5", "high"))                     # no effort picked: the one it ran on
        self.assertEqual(studio_core.session_settings(self._source()), ("claude-opus-5-5", "high"))

    def test_a_closed_account_gets_the_entry_before_it_opens(self):
        sess = self._source(model="claude-opus-5", effort="xhigh")
        self.assertTrue(studio_core.prewrite_entry(sess, "Dev", "claude-opus-5", "xhigh"))
        data = self._dest()
        self.assertEqual((data["sessionId"], data["cliSessionId"]), (f"local_{CLI}", CLI))
        self.assertEqual((data["model"], data["effort"], data["isArchived"]), ("claude-opus-5", "xhigh", False))
        self.assertNotIn("remoteMcpServersConfig", data)                 # tied to the account it left

    def test_an_entry_already_there_only_gets_the_two_values(self):
        (self.dest / f"local_{CLI}.json").write_text(json.dumps({"cliSessionId": CLI, "title": "theirs",
                                                                 "model": "claude-haiku-5-5"}), encoding="utf-8")
        self.assertTrue(studio_core.prewrite_entry(self._source(), "Dev", "claude-opus-5", "max"))
        data = self._dest()
        self.assertEqual((data["title"], data["model"], data["effort"]), ("theirs", "claude-opus-5", "max"))

    def test_one_the_owner_deleted_there_is_left_deleted(self):
        (self.dest / f"deleted_{CLI}.json").write_text("{}", encoding="utf-8")
        self.assertFalse(studio_core.prewrite_entry(self._source(), "Dev", "claude-opus-5", "high"))
        self.assertFalse((self.dest / f"local_{CLI}.json").exists())

    def test_main_is_never_written(self):
        self.assertFalse(studio_core.prewrite_entry(self._source(), studio_core.MAIN_KEY, "m", "high"))
        self.assertEqual(studio_core.keep_session_settings(studio_core.MAIN_KEY, CLI, "m", "high"), "main")

    def test_an_open_idle_window_is_restarted_with_the_values_written_while_closed(self):
        (self.dest / f"local_{CLI}.json").write_text(json.dumps({"cliSessionId": CLI, "model": "claude-opus-5-5"}),
                                                     encoding="utf-8")
        order = []

        def restart(key, between):
            order.append(("closed", key))
            between()
            order.append(("reopened", key))

        with mock.patch.object(studio_core, "window_plan", return_value="restart"), \
                mock.patch.object(studio_core, "restart_account", side_effect=restart), \
                mock.patch.object(studio_core, "open_session_in_account") as opened:
            self.assertEqual(studio_core.keep_session_settings("Dev", CLI, "claude-opus-5", "xhigh"), "kept")
        self.assertEqual(order, [("closed", "Dev"), ("reopened", "Dev")])
        self.assertEqual((self._dest()["model"], self._dest()["effort"]), ("claude-opus-5", "xhigh"))
        opened.assert_called_once_with("Dev", CLI)                      # back on the moved session

    def test_no_restart_when_it_already_has_them(self):
        (self.dest / f"local_{CLI}.json").write_text(
            json.dumps({"cliSessionId": CLI, "model": "claude-opus-5", "effort": "xhigh"}), encoding="utf-8")
        with mock.patch.object(studio_core, "restart_account") as restart:
            self.assertEqual(studio_core.keep_session_settings("Dev", CLI, "claude-opus-5", "xhigh"), "kept")
        restart.assert_not_called()

    def test_a_window_that_is_answering_is_never_cut_short(self):
        (self.dest / f"local_{CLI}.json").write_text(json.dumps({"cliSessionId": CLI}), encoding="utf-8")
        with mock.patch.object(studio_core, "window_plan", return_value="later"), \
                mock.patch.object(studio_core, "restart_account") as restart:
            self.assertEqual(studio_core.keep_session_settings("Dev", CLI, "claude-opus-5", "xhigh"), "later")
        restart.assert_not_called()
        self.assertIn("claude-opus-5", studio_core.settings_note("claude-opus-5", "xhigh", "later"))
        self.assertEqual(studio_core.settings_note("claude-opus-5", "xhigh", "kept"), "")

    def test_a_closed_target_is_opened_on_the_entry_the_move_wrote(self):
        self._reply("claude-opus-5", "xhigh")
        sess = self._source(model="claude-opus-5", effort="xhigh")
        with mock.patch.object(studio_core, "session_runs", return_value=[]), \
                mock.patch.object(studio_core, "find_profile_windows", return_value={}), \
                mock.patch.object(studio_core, "open_session_in_account") as opened, \
                mock.patch.object(studio_core, "deliver_session") as deliver:
            res = studio_core.resume_in_account(sess, "Dev")
        deliver.assert_not_called()
        opened.assert_called_once_with("Dev", CLI)
        self.assertEqual((res["status"], res["settings"], res["model"], res["effort"]),
                         ("opened", "kept", "claude-opus-5", "xhigh"))
        self.assertEqual(self._dest()["effort"], "xhigh")

    def test_a_compact_copy_runs_on_the_session_model_not_a_fixed_default(self):
        self._reply("claude-opus-5", "max")
        sess = self._source()                                           # nothing picked in its window
        self.assertEqual(studio_core.session_settings(sess), ("claude-opus-5", "max"))


if __name__ == "__main__":
    unittest.main()
