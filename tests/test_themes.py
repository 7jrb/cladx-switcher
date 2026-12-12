# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Twelve account themes: a new account takes one no other account has, and no existing account
ever changes its look by itself."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import engine  # noqa: E402
import studio_core  # noqa: E402
import taskbar_tagger  # noqa: E402

HEX = dict(taskbar_tagger.THEMES)


class ThemeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for p in (mock.patch.object(engine, "PROJECT_DIR", self.root),
                  mock.patch.object(engine, "PROFILES_DIR", self.root / engine.CLAUDE.profiles_dirname),
                  mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "studio_meta.json"),
                  mock.patch.object(studio_core, "join_warmup")):
            p.start()
            self.addCleanup(p.stop)

    def account(self, name: str, color: str | None = None) -> None:
        (self.root / engine.CLAUDE.profiles_dirname / name).mkdir(parents=True)
        if color:
            studio_core.set_profile_color(name, color)

    def test_twelve_themes_each_with_its_own_art(self):
        self.assertEqual(len(taskbar_tagger.THEMES), 12)
        self.assertEqual(len(set(HEX.values())), 12)
        missing = [n for n, _ in taskbar_tagger.THEMES if taskbar_tagger.theme_png(n) is None]
        self.assertEqual(missing, [])

    def test_a_new_account_takes_the_first_theme_nobody_has(self):
        self.account("A", HEX["blue"])
        self.account("B", HEX["red"])
        self.account("C", HEX["white"])
        self.assertEqual(studio_core.suggest_new_profile_color(), HEX["purple"])
        for i, (name, hx) in enumerate(taskbar_tagger.THEMES):
            if hx not in (HEX["blue"], HEX["red"], HEX["white"], HEX["purple"]):
                self.account(f"X{i}", hx)
        self.assertEqual(studio_core.suggest_new_profile_color(), HEX["purple"])
        self.account("D", HEX["purple"])                         # all twelve taken now
        self.account("E", HEX["blue"])
        self.assertEqual(studio_core.suggest_new_profile_color(), HEX["red"])   # the first one only once

    def test_creating_an_account_without_a_colour_uses_a_free_theme(self):
        for name, hx in taskbar_tagger.THEMES[:6]:
            self.account(name, hx)
        studio_core.create_safe_profile("Seventh")
        self.assertEqual(studio_core.get_profile_color("Seventh"), HEX["sunset"])
        self.assertEqual(studio_core.get_profile_theme("Seventh"), "sunset")

    def test_no_existing_account_changes_its_look(self):
        # a number-picked theme still cycles over the first six, whatever was added after them
        self.assertEqual([studio_core.theme_color_for_number(n) for n in range(2, 10)],
                         [hx for _, hx in taskbar_tagger.LEGACY_THEMES] + [HEX["blue"], HEX["red"]])
        # an older free-form colour still snaps to one of the first six, never a newer theme
        legacy = {n for n, _ in taskbar_tagger.LEGACY_THEMES}
        for old in ("#FB923C", "#22D3EE", "#F472B6", "#FACC15"):               # orange-, cyan-, pink-, gold-ish
            self.assertIn(taskbar_tagger.theme_for_color(old), legacy, old)
        # an exact theme colour is that theme, old or new
        for name, hx in taskbar_tagger.THEMES:
            self.assertEqual(taskbar_tagger.theme_for_color(hx.lower()), name)

    def test_who_has_each_theme(self):
        self.account("A", HEX["green"])
        self.account("B", HEX["green"])
        self.account("C", HEX["lagoon"])
        used = studio_core.themes_in_use()
        self.assertEqual(sorted(used[HEX["green"]]), ["A", "B"])
        self.assertEqual(used[HEX["lagoon"]], ["C"])


class WriteWhileReadTests(unittest.TestCase):
    """Saving a file another process is reading for a moment waits for it instead of failing."""

    def test_a_brief_refusal_is_waited_out(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = Path(tmp.name) / "studio_meta.json"
        target.write_text("{}", encoding="utf-8")
        real = Path.replace
        refusals = [PermissionError(5, "Access is denied")] * 3

        def flaky(self_path, dst):
            if refusals:
                raise refusals.pop()
            return real(self_path, dst)

        with mock.patch.object(Path, "replace", flaky), mock.patch.object(engine.time, "sleep") as wait:
            engine._write_atomic(target, b'{"a": 1}')
        self.assertEqual(target.read_text(encoding="utf-8"), '{"a": 1}')
        self.assertEqual(wait.call_count, 3)

    def test_a_lasting_refusal_still_fails(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = Path(tmp.name) / "x.json"
        with mock.patch.object(Path, "replace", side_effect=PermissionError(5, "Access is denied")),                 mock.patch.object(engine.time, "sleep"):
            with self.assertRaises(PermissionError):
                engine._write_atomic(target, b"{}")
        self.assertEqual(list(Path(tmp.name).iterdir()), [])          # no temporary file left behind


if __name__ == "__main__":
    unittest.main()
