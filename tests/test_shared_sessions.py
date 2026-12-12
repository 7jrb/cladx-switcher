# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Shared session library: sessions spread to every account, stay current, and respect removals."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import i18n
import shared_sessions
import studio_core

i18n.set_language("ar", persist=False)

T0 = 1_796_000_000_000          # ms, like Claude's own timestamps


class SharedSessionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.projects = self.root / "projects" / "D--proj"
        self.projects.mkdir(parents=True)
        self.snaps = [self._account(studio_core.MAIN_KEY, "Main", main=True),
                      self._account("A", "PRO"), self._account("B", "ULTRA")]
        self._patches = [
            mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "studio_meta.json"),
            mock.patch.object(studio_core, "_PROJECTS_ROOT", self.root / "projects"),
            mock.patch.object(studio_core, "list_account_snapshots", lambda **_k: self.snaps),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self) -> None:
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    # --- helpers --- #
    def _account(self, key: str, name: str, *, main: bool = False) -> studio_core.AccountSnapshot:
        ud = self.root / key / "Claude"
        (ud / "claude-code-sessions" / f"acct-{key}" / "org").mkdir(parents=True)
        (ud / "config.json").write_text(json.dumps({"lastKnownAccountUuid": f"acct-{key}"}), encoding="utf-8")
        return studio_core.AccountSnapshot(key=key, display_name=name, is_main=main, profile_dir=ud.parent,
                                           userdata_dir=ud, color_hex="#fff")

    def _dir(self, key: str) -> Path:
        return self.root / key / "Claude" / "claude-code-sessions" / f"acct-{key}" / "org"

    def _session(self, key: str, sid: str, *, cli: str = "", activity: int = T0, title: str = "Fix bug",
                 jsonl_age: float = 3600, **extra) -> Path:
        cli = cli or f"cli-{sid}"
        data = {"sessionId": f"local_{sid}", "cliSessionId": cli, "cwd": "D:/proj", "title": title,
                "createdAt": T0, "lastActivityAt": activity, "isArchived": False, **extra}
        path = self._dir(key) / f"local_{sid}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        jsonl = self.projects / f"{cli}.jsonl"
        jsonl.write_text("{}\n", encoding="utf-8")
        old = time.time() - jsonl_age
        os.utime(jsonl, (old, old))
        return path

    def _names(self, key: str) -> set[str]:
        return {p.name for p in self._dir(key).glob("local_*.json")}

    # --- tests --- #
    def test_off_by_default(self) -> None:
        self.assertFalse(shared_sessions.enabled())
        shared_sessions.set_enabled(True)
        self.assertTrue(shared_sessions.enabled())

    def test_session_spreads_to_every_account_but_never_into_main(self) -> None:
        self._session("A", "s1")
        self._session(studio_core.MAIN_KEY, "m1")
        res = shared_sessions.sync()
        self.assertEqual(self._names("B"), {"local_s1.json", "local_m1.json"})
        self.assertEqual(self._names("A"), {"local_s1.json", "local_m1.json"})
        self.assertEqual(self._names(studio_core.MAIN_KEY), {"local_m1.json"})
        self.assertEqual(len(res.added), 3)
        self.assertFalse(shared_sessions.sync().changed, "a second run has nothing to do")

    def test_removed_copy_is_not_brought_back(self) -> None:
        self._session("A", "s1")
        shared_sessions.sync()
        (self._dir("B") / "local_s1.json").unlink()
        shared_sessions.sync()
        self.assertNotIn("local_s1.json", self._names("B"))

    def test_deleted_or_archived_marker_blocks_the_copy(self) -> None:
        self._session("A", "s1")
        self._session("A", "s2")
        (self._dir("B") / "deleted_s1").write_text("", encoding="utf-8")
        (self._dir("B") / "archived-sessions.idx").write_text(json.dumps({"archived": ["local_s2"]}), encoding="utf-8")
        shared_sessions.sync()
        self.assertEqual(self._names("B"), set())

    def test_archived_sessions_and_compact_relays_stay_put(self) -> None:
        self._session("A", "s1", isArchived=True)
        self._session("A", "s2", compactSourceCliId="cli-other")
        self._session("A", "s3", title="Release (خفيف)")
        shared_sessions.sync()
        self.assertEqual(self._names("B"), set())

    def test_account_without_code_tab_is_reported(self) -> None:
        extra = studio_core.AccountSnapshot(key="C", display_name="NEW", is_main=False,
                                            profile_dir=self.root / "C", userdata_dir=self.root / "C" / "Claude",
                                            color_hex="#fff")
        self.snaps.append(extra)
        self._session("A", "s1")
        self.assertEqual(shared_sessions.sync().not_ready, ["NEW"])

    def test_stale_copy_is_refreshed_keeping_its_own_archive_state(self) -> None:
        self._session("A", "s1")
        shared_sessions.sync()
        # the session continued in B, under a new CLI id and title
        self._session("B", "s1", cli="cli-new", activity=T0 + 60_000, title="Fix bug, part 2")
        stale = json.loads((self._dir("A") / "local_s1.json").read_text(encoding="utf-8"))
        stale["isArchived"] = True
        (self._dir("A") / "local_s1.json").write_text(json.dumps(stale), encoding="utf-8")
        res = shared_sessions.sync()
        now_a = json.loads((self._dir("A") / "local_s1.json").read_text(encoding="utf-8"))
        self.assertEqual(now_a["cliSessionId"], "cli-new")
        self.assertEqual(now_a["title"], "Fix bug, part 2")
        self.assertTrue(now_a["isArchived"], "the account's own archive choice is kept")
        self.assertEqual(res.refreshed, [("Fix bug, part 2", "PRO")])

    def test_a_copy_never_carries_the_other_accounts_connectors_or_bridge(self) -> None:
        self._session("A", "s1", remoteMcpServersConfig=[{"name": "A's drive"}], connectorKeyHolders=["a"],
                      bridgeSessionId="bridge-A", model="claude-opus-5-5")
        shared_sessions.sync()
        copy = json.loads((self._dir("B") / "local_s1.json").read_text(encoding="utf-8"))
        for k in ("remoteMcpServersConfig", "connectorKeyHolders", "bridgeSessionId"):
            self.assertNotIn(k, copy)
        self.assertEqual(copy["model"], "claude-opus-5-5")                # the session itself goes along
        # B goes on with it and has its own connectors; a refresh of A's copy keeps A's
        mine = json.loads((self._dir("B") / "local_s1.json").read_text(encoding="utf-8"))
        mine.update({"lastActivityAt": T0 + 60_000, "remoteMcpServersConfig": [{"name": "B's drive"}]})
        (self._dir("B") / "local_s1.json").write_text(json.dumps(mine), encoding="utf-8")
        shared_sessions.sync()
        a_copy = json.loads((self._dir("A") / "local_s1.json").read_text(encoding="utf-8"))
        self.assertEqual(a_copy["remoteMcpServersConfig"], [{"name": "A's drive"}])
        self.assertEqual(a_copy["bridgeSessionId"], "bridge-A")

    def test_session_in_use_is_not_spread_until_it_stops(self) -> None:
        self._session("A", "s1", jsonl_age=5)
        self.assertEqual(shared_sessions.sync().added, [])
        os.utime(self.projects / "cli-s1.jsonl", (time.time() - 3600,) * 2)
        self.assertEqual(shared_sessions.sync().added, [("Fix bug", "ULTRA")])

    def test_no_refresh_while_account_open_or_session_in_use(self) -> None:
        self._session("A", "s1")
        shared_sessions.sync()
        self._session("B", "s1", cli="cli-new", activity=T0 + 60_000, jsonl_age=5)
        res = shared_sessions.sync()
        self.assertEqual(res.refreshed, [])
        self.assertEqual(res.in_use, {"local_s1.json": "ULTRA"})
        self.assertEqual(shared_sessions.who_uses(), {"local_s1.json": "ULTRA"})
        os.utime(self.projects / "cli-new.jsonl", (time.time() - 3600,) * 2)
        self.snaps[1].running = True                       # PRO's Claude Desktop is open
        self.assertEqual(shared_sessions.sync().refreshed, [])
        self.snaps[1].running = False
        self.assertEqual(len(shared_sessions.sync().refreshed), 1)


if __name__ == "__main__":
    unittest.main()
