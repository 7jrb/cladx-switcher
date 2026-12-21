# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""Ended and free accounts: never recommended, never an autopilot target, and their cards go to the
bottom, stay or hide as Settings says, while their data stays where it is."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT))

import cladx  # noqa: E402
import studio_core  # noqa: E402
import studio_features  # noqa: E402

NOW = 1_800_000_000.0
DAY = 86400.0


def snap(key, five=0.0, seven=0.0, *, plan="Pro", ends=0.0, renews=False, signed_in=True):
    return studio_core.AccountSnapshot(
        key=key, display_name=key.title(), is_main=False, profile_dir=None, userdata_dir=None,
        color_hex="#336699", signed_in=signed_in, rows=[("5h", five, ""), ("7d", seven, "")],
        plan=plan, sub_ends=ends, sub_renews=renews)


class PlanInactiveTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(studio_core.plan_inactive(snap("a", plan="Free"), NOW), "free")
        self.assertEqual(studio_core.plan_inactive(snap("b", ends=NOW - 60), NOW), "ended")
        self.assertEqual(studio_core.plan_inactive(snap("c", plan="Free", ends=NOW - DAY), NOW), "ended")
        self.assertEqual(studio_core.plan_inactive(snap("d", ends=NOW + DAY), NOW), "")       # still running
        self.assertEqual(studio_core.plan_inactive(snap("e", ends=NOW - DAY, renews=True), NOW), "")
        self.assertEqual(studio_core.plan_inactive(snap("f", plan=""), NOW), "")              # unknown: usable

    def test_never_best_even_at_zero(self):
        free, ended, used = snap("free", plan="Free"), snap("ended", ends=1.0), snap("used", 60, 40)
        self.assertIs(studio_core.pick_best_account([free, ended, used]), used)
        self.assertIsNone(studio_core.pick_best_account([free, ended]))

    def test_never_an_autopilot_target(self):
        snaps = [snap("src", 100, 50), snap("free", plan="Free"), snap("ok", 30, 30)]
        target = studio_features.choose_relay_target(snaps, "src", ready=lambda _s: True)
        self.assertEqual(target.key, "ok")
        only = [snap("src", 100, 50), snap("free", plan="Free")]
        self.assertIsNone(studio_features.choose_relay_target(only, "src", ready=lambda _s: True))


class ArrangeCardsTests(unittest.TestCase):
    def _snaps(self):
        return [snap("free", plan="Free"), snap("busy", 70, 60), snap("ended", ends=NOW - DAY), snap("room", 10, 10)]

    def keys(self, cards):
        return [s.key for s in cards]

    def test_bottom(self):
        for smart in (True, False):
            shown, hidden = studio_features.arrange_cards(self._snaps(), smart=smart, mode="bottom", now=NOW)
            self.assertEqual(self.keys(shown)[2:], ["free", "ended"])
            self.assertEqual(hidden, [])

    def test_hidden(self):
        shown, hidden = studio_features.arrange_cards(self._snaps(), smart=False, mode="hidden", now=NOW)
        self.assertEqual(self.keys(shown), ["busy", "room"])
        self.assertEqual(self.keys(hidden), ["free", "ended"])

    def test_normal_keeps_them_in_place(self):
        shown, hidden = studio_features.arrange_cards(self._snaps(), smart=False, mode="normal", now=NOW)
        self.assertEqual(self.keys(shown), ["free", "busy", "ended", "room"])
        self.assertEqual(hidden, [])

    def test_mode_pref_defaults_to_bottom(self):
        with mock.patch.object(studio_core, "get_studio_pref", side_effect=lambda _k, d=None: d):
            self.assertEqual(studio_features.inactive_mode(), "bottom")
        with mock.patch.object(studio_core, "get_studio_pref", return_value="nonsense"):
            self.assertEqual(studio_features.inactive_mode(), "bottom")

    def test_cladx_says_why(self):
        d = cladx.account_dict(snap("free", plan="Free"), 1)
        self.assertEqual(d["inactive"], "free")
        self.assertFalse(d["best"])


class SettingsChoiceTests(unittest.TestCase):
    def test_choice_is_saved(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        import studio_dialogs

        saved = {}
        with mock.patch.object(studio_core, "set_studio_pref", side_effect=saved.__setitem__):
            dialog = studio_dialogs.SettingsDialog(None)
            self.assertEqual(dialog.inactive.currentData(), studio_features.inactive_mode())
            dialog.inactive.setCurrentIndex(dialog.inactive.findData("hidden"))
            dialog.deleteLater()
        self.assertEqual(saved.get(studio_features.INACTIVE_PREF), "hidden")


if __name__ == "__main__":
    unittest.main()
