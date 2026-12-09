# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The first-run welcome guide: four steps, pictures that follow the reading direction, skip."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtGui import QPixmap, QTransform  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import i18n  # noqa: E402
import studio_core  # noqa: E402
import studio_extras  # noqa: E402
import studio_widgets  # noqa: E402

app = QApplication.instance() or QApplication([])
GUIDE = studio_widgets.ASSETS_DIR / "guide"


class _Win(QWidget):
    pass


class WelcomeGuideTests(unittest.TestCase):
    def setUp(self):
        self.prefs = {}
        patcher = mock.patch.object(studio_core, "set_studio_pref",
                                    side_effect=lambda k, v: self.prefs.__setitem__(k, v))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.win = _Win()
        self.guide = studio_extras.WelcomeGuide(self.win)

    def test_four_steps_and_the_buttons_each_step_shows(self):
        g = self.guide
        self.assertEqual(g.pages.count(), 4)
        self.assertTrue(g.back.isHidden())                   # nothing to go back to on step 1
        self.assertFalse(g.skip.isHidden())
        for _ in range(3):
            g._go(1)
        self.assertEqual(g.pages.currentIndex(), 3)
        self.assertFalse(g.back.isHidden())
        self.assertTrue(g.skip.isHidden())                   # the last step has Start instead
        self.assertEqual(g.next.text(), i18n.tr('ابدأ'))

    def test_skip_closes_and_counts_as_seen(self):
        self.guide.skip.click()
        self.assertEqual(self.prefs.get("onboarded"), True)
        self.assertNotIn("autopilot", self.prefs)            # skipping changes no setting

    def test_every_step_picture_is_shipped_and_shown(self):
        for name in ("accounts", "relay", "auto"):
            self.assertTrue((GUIDE / f"{name}.png").is_file(), name)
        arts = self.guide.findChildren(studio_extras._GuideArt)
        self.assertEqual(len(arts), 3)
        self.assertTrue(all(not a.isHidden() for a in arts))


class LanguageComboTests(unittest.TestCase):
    def test_other_languages_load_only_when_the_list_opens(self):
        box = studio_widgets.language_combo()
        self.assertEqual(box.count(), 1)                     # no CJK/Cyrillic text until it is opened
        self.assertEqual(box.currentData(), i18n.current())
        changes = []
        box.currentIndexChanged.connect(changes.append)
        box.fill()
        self.assertEqual(box.count(), len(i18n.LANGS))
        self.assertEqual(box.currentData(), i18n.current())  # still the same choice, no change signal
        self.assertEqual(changes, [])

    def test_each_dialog_gets_its_own_box(self):
        one, two = studio_widgets.language_combo(), studio_widgets.language_combo()
        self.assertIsNot(one, two)
        two.fill()
        self.assertEqual(one.count(), 1)
        self.assertTrue(hasattr(studio_widgets.load_asset_pixmap, "cache_info"))   # the decoded-art cache


class GuideArtTests(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("ar", persist=False)

    def _image(self, lang, drawn_for):
        i18n.set_language(lang, persist=False)
        return studio_extras._GuideArt("relay", 200, drawn_for=drawn_for).picture(QSize(720, 480)).toImage()

    def test_movement_follows_the_reading_direction(self):
        source = QPixmap(str(GUIDE / "relay.png"))
        flipped = source.transformed(QTransform().scale(-1, 1)).toImage()
        self.assertEqual(self._image("ar", "rtl"), source.toImage())
        self.assertEqual(self._image("en", "rtl"), flipped)
        self.assertEqual(self._image("ar", "ltr"), flipped)

    def test_only_the_scaled_copy_is_kept(self):
        art = studio_extras._GuideArt("accounts", 120)
        art.resize(300, 120)
        art.grab()
        self.assertLessEqual(art._pix.height(), 120 * art.devicePixelRatioF() + 1)

    def test_a_missing_picture_hides_its_slot(self):
        art = studio_extras._GuideArt("no-such-picture", 200)
        self.assertTrue(art.isHidden())
        art.grab()                                           # painting an empty slot is harmless


if __name__ == "__main__":
    unittest.main()
