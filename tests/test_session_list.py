# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The session list keeps what it read from each entry file, and is always what a fresh read gives."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import engine  # noqa: E402
import studio_core  # noqa: E402


class SessionListTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.folder = root / engine.CLAUDE.profiles_dirname / "Work" / "claude-code-sessions" / "acct" / "org"
        self.folder.mkdir(parents=True)
        self.reads: list[str] = []
        read_text = Path.read_text

        def counted(path, *args, **kwargs):
            if path.name.startswith("local_"):
                self.reads.append(path.name)
            return read_text(path, *args, **kwargs)

        for p in (mock.patch.object(engine, "PROJECT_DIR", root),
                  mock.patch.object(engine, "PROFILES_DIR", root / engine.CLAUDE.profiles_dirname),
                  mock.patch.object(engine, "default_slot_dir", return_value=None),
                  mock.patch.object(studio_core, "STUDIO_META_FILE", root / "data" / "studio_meta.json"),
                  mock.patch.object(studio_core, "map_running_profiles", return_value=({}, [], {})),
                  mock.patch.object(Path, "read_text", counted)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, name: str, *, age: float = 3600, **entry) -> Path:
        path = self.folder / f"local_{name}.json"
        path.write_text(json.dumps({"cliSessionId": f"cli-{name}", "title": name, "cwd": "D:\\p",
                                    "lastActivityAt": 1_800_000_000_000, **entry}), encoding="utf-8")
        at = time.time() - age
        os.utime(path, (at, at))
        return path

    def titles(self, **kw) -> list[str]:
        return sorted(s.title for s in studio_core.list_code_sessions(**kw))

    def test_only_a_file_that_changed_is_read_again(self) -> None:
        self.put("one")
        self.put("two", isArchived=True)
        self.assertEqual(self.titles(), ["one"])
        self.reads.clear()
        self.assertEqual(self.titles(), ["one"])
        self.assertEqual(self.titles(include_archived=True), ["one", "two"])
        self.assertEqual(self.reads, [])
        self.put("two", age=1800, title="two again")                     # out of the archive, renamed
        self.assertEqual(self.titles(), ["one", "two again"])
        self.assertEqual(self.reads, ["local_two.json"])

    def test_the_list_is_the_one_a_fresh_read_gives(self) -> None:
        self.put("a", lastActivityAt="2026-12-01T10:00:00Z", compactSourceCliId="x", distilledEstTokens=1200)
        self.put("b", title=None, customTitle="custom", cwd=None, projectPath="E:\\q", createdAt=1_700_000_000_000)
        self.put("c", title="", lastActivityAt=None)
        self.put("d", title="ملخص (خفيف)", isArchived=True)
        (self.folder / "local_bad.json").write_text("{not json", encoding="utf-8")
        (self.folder / "local_list.json").write_text("[]", encoding="utf-8")
        fresh = studio_core.list_code_sessions(include_archived=True)
        self.assertEqual(len(fresh), 4)
        self.assertEqual(studio_core.list_code_sessions(include_archived=True), fresh)
        self.assertEqual({s.title: (s.is_compact, s.raw_tokens, s.cwd) for s in fresh}, {
            "a": (True, 1200, "D:\\p"), "custom": (False, 0, "E:\\q"), "local_c": (False, 0, "D:\\p"),
            "ملخص (خفيف)": (True, 0, "D:\\p")})

    def test_a_caller_that_changes_an_entry_changes_only_its_own(self) -> None:
        self.put("one")
        mine = studio_core.list_code_sessions()[0]
        mine.title = mine.source_key = "changed"
        again = studio_core.list_code_sessions()[0]
        self.assertEqual((again.title, again.source_key), ("one", "Work"))

    def test_a_second_write_with_the_same_time_and_size_is_seen(self) -> None:
        path = self.put("one", age=0)
        stamp = path.stat().st_mtime_ns
        with mock.patch.object(studio_core.time, "time_ns", return_value=stamp):
            self.assertEqual(self.titles(), ["one"])
            self.put("one", age=0, title="two")                          # the same clock tick, the same length
            os.utime(path, ns=(stamp, stamp))
            self.assertEqual(self.titles(), ["two"])

    def test_a_file_that_went_away_is_not_kept(self) -> None:
        self.put("one")
        gone = self.put("two")
        self.titles()
        gone.unlink()
        self.assertEqual(self.titles(), ["one"])
        self.assertEqual([Path(p).name for p in studio_core._entry_fields], ["local_one.json"])


if __name__ == "__main__":
    unittest.main()
