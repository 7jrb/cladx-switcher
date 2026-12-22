# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The shared glass surfaces: switches, menus, glass dialogs and the danger confirmation."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QVBoxLayout  # noqa: E402

import glass  # noqa: E402

app = QApplication.instance() or QApplication([])


class SwitchCheckTests(unittest.TestCase):
    def test_it_is_still_a_checkbox(self):
        box = glass.SwitchCheck("Start with Windows", "Runs in the tray.")
        seen = []
        box.toggled.connect(seen.append)
        box.click()
        self.assertTrue(box.isChecked())
        self.assertEqual(seen, [True])

    def test_a_hint_makes_the_row_taller(self):
        plain = glass.SwitchCheck("Start with Windows")
        hinted = glass.SwitchCheck("Start with Windows", "Runs in the tray next to the clock.")
        self.assertGreater(hinted.heightForWidth(320), plain.heightForWidth(320))


class GlassMenuTests(unittest.TestCase):
    def test_header_is_a_disabled_first_line_and_submenus_are_glass(self):
        menu = glass.GlassMenu()
        menu.header("Work", "Open", "#DC2626")
        first = menu.actions()[0]
        self.assertFalse(first.isEnabled())
        self.assertTrue(menu.actions()[1].isSeparator())
        sub = menu.addMenu("Work modes")
        self.assertIsInstance(sub, glass.GlassMenu)
        self.assertTrue(menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))


class GlassifyTests(unittest.TestCase):
    def test_dialog_gets_a_header_and_room_for_its_shadow(self):
        dlg = QDialog()
        dlg.setWindowTitle("Settings")
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.addWidget(QLabel("body"))
        glass.glassify(dlg)
        self.assertTrue(dlg.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertEqual(dlg._glass_header.title.text(), "Settings")
        self.assertGreaterEqual(lay.contentsMargins().left(), glass.SHADOW + 18)
        glass.glassify(dlg)                                  # a second call changes nothing
        self.assertEqual(lay.count(), 2)


class FitToScreenTests(unittest.TestCase):
    def _dialog(self, rows):
        dialog = QDialog()
        lay = QVBoxLayout(dialog)
        body = QDialog()
        body_lay = QVBoxLayout(body)
        for i in range(rows):
            body_lay.addWidget(QLabel(f"Row {i}"))
        lay.addWidget(glass.FitScroll(body), 1)
        return dialog

    def test_a_tall_window_never_opens_past_the_screen(self):
        dialog = self._dialog(400)
        glass.fit_to_screen(dialog)
        avail = dialog.screen().availableGeometry()
        self.assertLessEqual(dialog.height(), avail.height())
        self.assertLessEqual(dialog.width(), avail.width())

    def test_a_short_window_keeps_its_own_size(self):
        dialog = self._dialog(3)
        want = dialog.sizeHint()
        glass.fit_to_screen(dialog)
        self.assertEqual(dialog.height(), want.height())

    def test_the_scroll_body_can_shrink_below_its_content(self):
        dialog = self._dialog(400)
        scroll = dialog.findChild(glass.FitScroll)
        self.assertLessEqual(scroll.minimumSizeHint().height(), 160)


class HeadingIconTests(unittest.TestCase):
    def test_every_window_and_heading_names_an_icon_that_ships(self):
        import re

        root = Path(__file__).resolve().parents[1]
        names = set()
        for path in (root / "app").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            names.update(re.findall(r'GLASS_ICON = "(\w+)"', text))
            names.update(re.findall(r"_section\(tr\('[^']*'\), \"(\w+)\"", text))
            names.update(re.findall(r"self\._page\(tr\('[^']*'\), \"(\w+)\"\)", text))
        names.discard("")
        self.assertGreaterEqual(len(names), 15)
        missing = sorted(n for n in names if glass.heading_pixmap(n, 22).isNull())
        self.assertEqual(missing, [])

    def test_every_menu_item_names_an_icon_that_ships(self):
        import re

        root = Path(__file__).resolve().parents[1]
        names = set()
        for path in (root / "app").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            names.update(re.findall(r'\bart="(\w+)"', text))
            names.update(re.findall(r'menu_icon\("(\w+)"\)', text))
        self.assertGreaterEqual(len(names), 20)
        missing = sorted(n for n in names if glass.menu_icon(n) is None)
        self.assertEqual(missing, [])

    def test_glass_menus_draw_icons_large_enough_for_the_art(self):
        from PySide6.QtWidgets import QStyle

        menu = glass.GlassMenu()
        self.assertEqual(menu.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize), glass.MENU_ICON)

    def test_the_header_shows_the_icon_before_the_title(self):
        dialog = QDialog()
        dialog.setWindowTitle("Settings")
        QVBoxLayout(dialog).addWidget(QLabel("body"))
        glass.glassify(dialog, icon="settings")
        header = dialog._glass_header
        self.assertIsNotNone(header.findChild(QLabel, "GlassTitleIcon"))
        lay = header.layout()
        self.assertEqual(lay.itemAt(0).widget().objectName(), "GlassTitleIcon")
        self.assertIs(lay.itemAt(1).widget(), header.title)

    def test_a_missing_icon_leaves_the_plain_title(self):
        dialog = QDialog()
        QVBoxLayout(dialog).addWidget(QLabel("body"))
        glass.glassify(dialog, icon="no_such_icon")
        self.assertIsNone(dialog._glass_header.findChild(QLabel, "GlassTitleIcon"))


class DangerConfirmTests(unittest.TestCase):
    def test_the_destructive_button_names_its_action_and_no_stays_default(self):
        import studio_ui

        box = studio_ui.build_brand_box(None, "warning", "Delete <Work>?", "Gone for good.",
                                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                        QMessageBox.StandardButton.No, action="Delete account", danger=True)
        yes = box.button(QMessageBox.StandardButton.Yes)
        self.assertEqual(yes.text(), "Delete account")
        self.assertEqual(yes.objectName(), "DangerBtn")
        self.assertIs(box.defaultButton(), box.button(QMessageBox.StandardButton.No))
        self.assertIn("Delete &lt;Work&gt;?", box.text())     # the title is escaped, never markup


class MoreGlassTests(unittest.TestCase):
    def test_plain_menus_become_glass_once(self):
        from PySide6.QtWidgets import QLineEdit

        field = QLineEdit("x")                               # the menu's parent: keep it alive
        menu = field.createStandardContextMenu()
        glass.glassify_menu(menu)
        glass.glassify_menu(menu)
        self.assertTrue(menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertTrue(menu._glass_menu)

    def test_empty_hint_follows_the_rows(self):
        from PySide6.QtWidgets import QTableWidget

        table = QTableWidget(0, 2)
        hint = glass.empty_hint(table, "Nothing yet.")
        self.assertFalse(hint.isHidden())
        table.insertRow(0)
        self.assertTrue(hint.isHidden())
        table.setRowCount(0)
        self.assertFalse(hint.isHidden())

    def test_input_box_is_glass_with_a_primary_save(self):
        from PySide6.QtWidgets import QDialogButtonBox

        dlg = glass._input(None, "Rename", "New name:")
        box = dlg.findChild(QDialogButtonBox)
        self.assertEqual(box.button(QDialogButtonBox.StandardButton.Ok).objectName(), "PrimaryBtn")
        dlg.setVisible(True)
        self.assertTrue(dlg.windowFlags() & Qt.WindowType.FramelessWindowHint)
        dlg.setVisible(False)


class MotionTests(unittest.TestCase):
    def test_switch_knob_slides_and_lands_on_the_new_state(self):
        from unittest import mock

        box = glass.SwitchCheck("Start with Windows")
        box.show()
        with mock.patch.object(glass, "_motion", return_value=True):
            box.setChecked(True)
        self.assertEqual(box._slide.state(), box._slide.State.Running)
        box._slide.setCurrentTime(box._slide.duration())
        self.assertEqual(box._t, 1.0)
        box.blockSignals(True)
        box.setChecked(False)                                # silent change: the paint still follows
        box.blockSignals(False)
        box.grab()                                           # paints even offscreen
        self.assertEqual(box._t, 0.0)
        box.hide()

    def test_count_to_ends_on_the_exact_figure(self):
        from unittest import mock

        import motion_fx

        label = QLabel()
        label.show()
        with mock.patch.object(motion_fx, "on", return_value=True):
            motion_fx.count_to(label, 1234, lambda v: f"{round(v):,}")
            anim = label._fx_count
            self.assertIsNotNone(anim)
            anim.setCurrentTime(anim.duration())
        self.assertEqual(label.text(), "1,234")
        with mock.patch.object(motion_fx, "on", return_value=False):
            motion_fx.count_to(label, 99, lambda v: f"{round(v):,}")
        self.assertEqual(label.text(), "99")
        label.hide()

    def test_an_ended_animation_may_hold_the_last_reference_to_its_widget(self):
        """It killed the whole process: the widget and its child animation were each deleted twice."""
        import weakref
        from unittest import mock

        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog

        import motion_fx

        gone = []
        with mock.patch.object(motion_fx, "on", return_value=True):
            for _ in range(4):
                label = QLabel()
                label.show()
                motion_fx.count_to(label, 1234, str)
                label._fx_count.setCurrentTime(label._fx_count.duration())
                gone.append(weakref.ref(label))
                del label
        box = QDialog()
        QTimer.singleShot(60, box.accept)
        box.exec()                                    # Qt frees what has ended in here
        import gc

        gc.collect()
        self.assertEqual([ref() for ref in gone], [None] * 4)

    def test_menu_highlight_follows_the_hovered_item(self):
        menu = glass.GlassMenu()
        first = menu.addAction("Open")
        menu.addSeparator()
        second = menu.addAction("Rename")
        menu._hover(first)
        self.assertEqual(menu._pill, menu._item_rect(first))
        self.assertIsNone(menu._item_rect(menu.actions()[1]))          # separators never light up
        menu._hover(second)                                             # hidden menu: jumps, no glide
        self.assertEqual(menu._pill, menu._item_rect(second))


class ClickRingTests(unittest.TestCase):
    def _click(self, name: str) -> list[bool]:
        """Click a button named `name`; one entry per ring, True when it lets clicks through."""
        from unittest import mock

        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPushButton

        glass.install(app)
        host = QDialog()
        lay = QVBoxLayout(host)
        button = QPushButton("Save")
        button.setObjectName(name)
        lay.addWidget(button)
        host.show()
        with mock.patch.object(glass, "_motion", return_value=True):
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        rings = [r.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                 for r in host.findChildren(glass._ClickRing)]
        host.hide()
        return rings

    def test_a_clicked_button_sends_out_one_ring(self):
        self.assertEqual(self._click("PrimaryBtn"), [True])

    def test_close_buttons_get_no_ring(self):
        self.assertEqual(self._click("GlassClose"), [])


if __name__ == "__main__":
    unittest.main()
