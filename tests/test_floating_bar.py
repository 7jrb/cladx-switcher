# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The floating bar shows every account whole and within reach, however many there are and however narrow
the screen is: when it opens, after every refresh, and wherever it is dropped."""
from __future__ import annotations

import os
import sys
import unittest
from itertools import combinations
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import glass  # noqa: E402
import i18n  # noqa: E402
import studio_core  # noqa: E402
import studio_ui  # noqa: E402

app = QApplication.instance() or QApplication([])
NAMES = ("Main", "Work", "Dev", "marketing.team", "شغل", "R&D")


def accounts(n: int, used: float = 61.0) -> list[studio_core.AccountSnapshot]:
    """`n` made-up accounts; every fourth has not been read yet."""
    out = []
    for i in range(n):
        name = NAMES[i % len(NAMES)] + (f" {i}" if i >= len(NAMES) else "")
        out.append(studio_core.AccountSnapshot(
            key=f"key{i}", display_name=name, is_main=False, profile_dir=None, userdata_dir=None, color_hex="#2563EB",
            signed_in=True, account_label=f"account{i}@example.com", rows=[] if i % 4 == 3 else [("7d", used, "")]))
    return out


class FloatingBarTests(unittest.TestCase):
    def setUp(self) -> None:
        self.prefs: dict = {}
        self.area = QRect(0, 0, 1536, 816)                       # 1920 x 1080 at 125 %, above the taskbar
        for patch in (
            mock.patch.object(studio_core, "get_studio_pref", lambda name, default=None: self.prefs.get(name, default)),
            mock.patch.object(studio_core, "set_studio_pref", self.prefs.__setitem__),
            mock.patch.object(studio_core, "get_profile_alias", return_value=""),
            mock.patch.object(studio_core, "profile_picture", return_value=None),
            mock.patch.object(studio_ui.FloatingSwitcher, "_area", lambda _bar: self.area),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(i18n.set_language, "ar", persist=False)

    def bar(self, n: int, used: float = 61.0) -> studio_ui.FloatingSwitcher:
        bar = studio_ui.FloatingSwitcher()
        self.addCleanup(bar.deleteLater)
        self.addCleanup(bar.close)
        bar.update_accounts(accounts(n, used))
        bar.place_smartly()
        bar.show()
        app.processEvents()
        return bar

    def card(self, bar) -> QRect:
        m = glass.MENU_SHADOW
        return bar.geometry().adjusted(m, m, -m, -m)

    def assert_whole(self, bar, n: int) -> None:
        self.assertEqual([p.isVisible() for p in bar._pills], [True] * n)
        inside = bar.rect().adjusted(*[glass.MENU_SHADOW * s for s in (1, 1, -1, -1)])
        for button in (*bar._pills, bar._refresh_btn, bar._studio_btn):
            need, has = button.sizeHint(), button.size()
            self.assertTrue(has.width() >= need.width() and has.height() >= need.height(),
                            f"{button.accessibleName()!r} has {has} and needs {need}")
            self.assertTrue(inside.contains(button.geometry()), button.accessibleName())
        for pill in bar._pills:                                  # the icon, the name and the usage side by side
            wide = pill.fontMetrics().horizontalAdvance
            self.assertGreaterEqual(pill.width(), 18 + wide(pill.name if pill.text() else "") + wide(pill.usage))
        for a, b in combinations(bar._pills, 2):
            self.assertFalse(a.geometry().intersects(b.geometry()))
        self.assertLessEqual(bar.width(), self.area.width())
        self.assertTrue(self.area.contains(self.card(bar)), f"{self.card(bar)} is not inside {self.area}")

    def test_no_account_is_cut_on_any_screen(self):
        for lang in ("ar", "en"):
            i18n.set_language(lang, persist=False)
            for scaling, width, height in ((100, 1920, 1020), (125, 1536, 816), (200, 960, 510)):
                self.area = QRect(0, 0, width, height)
                for n in (1, 6, 12, 17, 30):
                    with self.subTest(lang=lang, scaling=scaling, accounts=n):
                        self.assert_whole(self.bar(n), n)

    def test_a_refresh_on_screen_cuts_nothing(self):
        """New pills on a visible bar were measured while still hidden: five accounts shrank to 356 px."""
        bar = self.bar(6)
        size, pills = bar.size(), list(bar._pills)
        bar.update_accounts(accounts(6))
        app.processEvents()
        self.assertEqual(bar.size(), size)
        self.assertEqual(bar._pills, pills)                      # the same buttons: a click under way still lands
        for n in (12, 30, 5, 0, 17):                             # accounts come and go while it is open
            bar.update_accounts(accounts(n, 100.0))
            app.processEvents()
            self.assert_whole(bar, n)

    def test_the_names_are_the_last_to_go(self):
        bar = self.bar(12)
        one_line, two_lines, no_label = (bar._arrange(*form) for form in bar.FORMS)
        for width, form in ((one_line, (True, 1, True)), (one_line - 1, (True, 2, True)),
                            (two_lines - 1, (True, 2, False)), (no_label - 1, (False, 2, False))):
            self.area = QRect(0, 0, width, 816)
            bar = self.bar(12)
            self.assertEqual(bar.form, form)
            self.assert_whole(bar, 12)
        # now a pill is an icon and a percentage, and its tooltip has the name, over any app's window
        self.assertEqual({p.text() for p in bar._pills}, {""})
        self.assertEqual({p.usage for p in bar._pills}, {"61%", "–"})
        for pill, snap in zip(bar._pills, accounts(12)):
            self.assertIn(snap.display_name, pill.toolTip())
            self.assertIn(snap.display_name[:14], pill.accessibleName())
        self.assertEqual(bar._studio_btn.toolTip(), i18n.tr('لوحة التحكم'))
        self.assertTrue(bar.testAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips))

    def test_a_growing_percentage_does_not_flip_it_to_and_fro(self):
        bar = self.bar(6, used=9.0)
        self.area = QRect(0, 0, bar.width(), 816)                # one line just fits
        bar.update_accounts(accounts(6, 9.0))
        self.assertEqual(bar.form, (True, 1, True))
        bar.update_accounts(accounts(6, 10.0))
        self.assertEqual(bar.form, (True, 2, True))
        bar.update_accounts(accounts(6, 9.0))
        self.assertEqual(bar.form, (True, 2, True))
        bar.update_accounts(accounts(4, 9.0))                    # room to spare
        self.assertEqual(bar.form, (True, 1, True))

    def test_name_and_usage_are_drawn_apart(self):
        """In one text the figures after an Arabic name came out as "5 %43 …h"."""
        bar = self.bar(6)
        self.assertEqual([(p.text(), p.usage) for p in bar._pills[4:]], [("شغل", "61% 7d"), ("R&&D", "61% 7d")])

    def test_every_pill_switches_to_its_own_account(self):
        bar, seen = self.bar(12), []
        bar.switch_requested.connect(seen.append)
        bar.update_accounts(accounts(12, 70.0))
        for pill in bar._pills:
            QTest.mouseClick(pill, Qt.MouseButton.LeftButton)
        self.assertEqual(seen, [f"key{i}" for i in range(12)])

    def test_a_saved_spot_too_near_an_edge(self):
        self.area = app.primaryScreen().availableGeometry()
        self.prefs["floating_pos"] = [self.area.right() - 100, self.area.bottom() - 60]     # it was smaller then
        self.assert_whole(self.bar(6), 6)

    def test_opened_before_the_accounts_are_read(self):
        """Empty at first, in the bottom right corner: it grows from there, not off the screen."""
        self.area = app.primaryScreen().availableGeometry()
        bar = self.bar(0)
        gap = self.area.right() - self.card(bar).right()
        bar.update_accounts(accounts(6))
        self.assert_whole(bar, 6)
        self.assertEqual(self.area.right() - self.card(bar).right(), gap)

    def test_dropped_over_an_edge_it_comes_back(self):
        bar = self.bar(6)
        for spot in (QPoint(5000, 5000), QPoint(-5000, -5000)):
            QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=QPoint(16, 40))
            bar.move(spot)
            bar.update_accounts(accounts(6, 100.0))              # a refresh leaves it in the hand that drags it
            self.assertEqual(bar.pos(), spot)
            QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=QPoint(16, 40))
            self.assert_whole(bar, 6)
            self.assertEqual(self.prefs["floating_pos"], [bar.x(), bar.y()])

    def test_it_grows_away_from_the_corner_it_is_in(self):
        bar = self.bar(3)
        bar.move(5000, 5000)
        bar._fit()                                               # the bottom right corner
        corner = self.card(bar).bottomRight()
        self.assertEqual(corner, self.area.bottomRight())
        for n in (12, 30, 3):
            bar.update_accounts(accounts(n))
            self.assertEqual(self.card(bar).bottomRight(), corner)

    def test_another_scaling_fits_it_again(self):
        bar = self.bar(6)
        bar._settle.setInterval(0)
        self.area = QRect(0, 0, 768, 408)                        # the same screen from 125 % to 250 %
        app.primaryScreen().availableGeometryChanged.emit(self.area)
        QTest.qWait(20)
        self.assert_whole(bar, 6)


if __name__ == "__main__":
    unittest.main()
