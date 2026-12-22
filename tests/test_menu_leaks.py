# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The tray menu and the window's popup menus: rebuilt or opened any number of times, they leave no
QMenu behind; the tray menu is rebuilt only when it changed, and never while it is open."""
from __future__ import annotations

import gc
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QPoint, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu  # noqa: E402

import engine  # noqa: E402
import glass  # noqa: E402
import gpt_accounts  # noqa: E402
import i18n  # noqa: E402
import studio_core  # noqa: E402
import studio_quick  # noqa: E402
import studio_ui  # noqa: E402

app = QApplication.instance() or QApplication([])


class _Window(studio_quick.StudioQuickWindow):
    """The real menus on a bare window: no QML view, timers, threads or tray icon."""

    def __init__(self):
        QMainWindow.__init__(self)
        self._tray = None
        self._snapshots = [_snap("Main", is_main=True), _snap("Work"), _snap("Dev", used=60.0)]
        self.claude_updater = SimpleNamespace(active=False, start=lambda: None)
        self._init_tray()


def _snap(key: str, *, is_main: bool = False, used: float = 20.0) -> studio_core.AccountSnapshot:
    return studio_core.AccountSnapshot(key=key, display_name=key, is_main=is_main, profile_dir=None, userdata_dir=None,
                                       color_hex="#2563EB", signed_in=True, rows=[("5h", used, ""), ("7d", 5.0, "")])


def _entry(n: int) -> studio_core.CodeSessionEntry:
    return studio_core.CodeSessionEntry(source_key="Work", source_name="Work", account_uuid="", org_uuid="",
                                        filename="f", file_path=Path("f"), cli_session_id=f"c{n}", title=f"T-{n}",
                                        cwd=r"C:\code\shop", last_activity="", sort_ts=n)


def _settle() -> None:
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()


class MenuTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for patch in (
                mock.patch.object(engine, "RUNTIME_DIR", self.root),
                mock.patch.object(studio_core, "STUDIO_META_FILE", self.root / "meta.json"),
                mock.patch.object(gpt_accounts, "account_keys", return_value=[]),
                mock.patch.object(gpt_accounts, "main_home", return_value=self.root / "codex"),
                mock.patch.object(gpt_accounts, "list_accounts", return_value=[]),
                mock.patch.object(studio_core, "list_code_sessions", return_value=[_entry(1), _entry(2)]),
                mock.patch.object(studio_core, "running_sessions", return_value={}),
                mock.patch.object(studio_core, "relay_target_ready", return_value=True),
                mock.patch.object(studio_ui, "_account_icon", side_effect=lambda *_a: studio_ui.QIcon()),
                mock.patch.object(studio_ui, "QSystemTrayIcon"),
                mock.patch.object(glass, "grab_backdrop", return_value=None)):
            patch.start()
            self.addCleanup(patch.stop)
        lang = i18n.current()
        self.addCleanup(i18n.set_language, lang)
        self.win = _Window()
        self.addCleanup(self._drop_window)
        self.win._rebuild_tray_menu()
        _settle()

    def _drop_window(self):
        self.win._tray_menu.close()
        self.win._tray_menu.deleteLater()
        self.win.deleteLater()
        self.win = None
        _settle()

    def tray_menus(self) -> int:
        return len(self.win._tray_menu.findChildren(QMenu))

    def first(self):
        """The menu's first item: a new object after each rebuild."""
        return self.win._tray_menu.actions()[0]


class TrayMenuTests(MenuTestCase):
    def test_a_hundred_rebuilds_keep_the_same_number_of_menus(self):
        before = self.tray_menus()
        everywhere = sum(isinstance(w, QMenu) for w in app.allWidgets())
        for n in range(100):
            self.win._rescue_count = n + 1
            self.win._rebuild_tray_menu()
        _settle()
        self.assertEqual(self.tray_menus(), before)
        self.assertEqual(sum(isinstance(w, QMenu) for w in app.allWidgets()), everywhere)

    def test_nothing_changed_is_not_a_rebuild(self):
        first = self.first()
        self.win._rebuild_tray_menu()
        self.assertIs(self.first(), first)

    def test_each_thing_it_shows_rebuilds_it(self):
        import studio_features

        win, work = self.win, self.win._snapshots[1]
        picture = studio_core.profile_picture_path("Work")
        release = SimpleNamespace(version="9.9.9")

        def add_picture():
            picture.parent.mkdir(parents=True, exist_ok=True)
            picture.write_bytes(b"png")

        changes = {
            "language": lambda: i18n.set_language("en" if i18n.current() != "en" else "ar"),
            "update found": lambda: setattr(win, "_update_release", release),
            "update running": lambda: setattr(win, "_update_busy", 0.0),
            "stopped sessions": lambda: setattr(win, "_rescue_count", 3),
            "usage": lambda: setattr(work, "rows", [("5h", 33.0, ""), ("7d", 5.0, "")]),
            "the best account": lambda: setattr(win._snapshots[0], "signed_in", False),
            "opened": lambda: setattr(work, "running", True),
            "name": lambda: setattr(work, "display_name", "Work 2"),
            "short name": lambda: studio_core.set_profile_alias("Work", "Mine"),
            "theme": lambda: setattr(work, "color_hex", "#DC2626"),
            "picture": add_picture,
            "one account more": lambda: win._snapshots.append(_snap("New")),
            "ChatGPT accounts": lambda: setattr(gpt_accounts.account_keys, "return_value", ["GPT"]),
            "autopilot": lambda: studio_core.set_studio_pref("autopilot", "auto"),
            "default move": lambda: studio_core.set_studio_pref("relay_mode", 0),
            "work modes": lambda: studio_features.save_work_mode("Morning", ["Work"]),
        }
        for what, change in changes.items():
            with self.subTest(what):
                win._rebuild_tray_menu()
                sig, recent = win._tray_sig, win._tray_recent
                change()
                win._rebuild_tray_menu()
                self.assertNotEqual(win._tray_sig, sig)
                self.assertIsNot(win._tray_recent, recent)

    def test_a_rebuild_asked_for_while_it_is_open_waits_until_it_closes(self):
        menu = self.win._tray_menu
        menu.popup(QPoint(0, 0))
        recent, before = self.win._tray_recent, self.tray_menus()
        self.win._rescue_count = 4
        self.win._rebuild_tray_menu()
        _settle()
        self.assertTrue(menu.isVisible())
        self.assertIs(self.win._tray_recent, recent)
        self.assertEqual(self.tray_menus(), before)
        menu.close()
        _settle()
        self.assertIsNot(self.win._tray_recent, recent)
        self.assertIn("4", self.first().text())
        self.assertEqual(self.tray_menus(), before)

    def test_an_open_submenu_counts_as_open(self):
        recent = self.win._tray_recent
        recent.popup(QPoint(0, 0))
        self.win._rescue_count = 4
        self.win._rebuild_tray_menu()
        self.assertIs(self.win._tray_recent, recent)
        recent.close()
        self.win._rebuild_tray_menu()
        self.assertIsNot(self.win._tray_recent, recent)

    def test_it_never_opens_on_something_old(self):
        studio_core.set_studio_pref("autopilot", "auto")         # changed in Settings: nobody asked for a rebuild
        recent = self.win._tray_recent
        self.win._tray_menu.popup(QPoint(0, 0))
        self.assertIsNot(self.win._tray_recent, recent)
        self.win._tray_menu.close()

    def test_recent_sessions_are_read_again_at_each_opening_and_pile_up_no_menus(self):
        counts = set()
        for n in range(20):
            studio_core.list_code_sessions.return_value = [_entry(n), _entry(n + 100)]
            self.win._tray_menu.popup(QPoint(0, 0))
            recent = self.win._tray_recent
            recent.aboutToShow.emit()
            recent.aboutToShow.emit()                            # hovered twice: read once
            titles = [a.text() for a in recent.actions() if a.menu()]
            self.assertEqual(len(titles), 2)
            self.assertTrue(any(f"T-{n + 100}" in t for t in titles), titles)
            self.win._tray_menu.close()
            _settle()
            counts.add(self.tray_menus())
        self.assertEqual(len(counts), 1, counts)
        self.assertEqual(studio_core.list_code_sessions.call_count, 20)

    def test_a_submenu_whose_item_still_has_a_window_open_is_kept(self):
        before = self.tray_menus()

        def in_the_windows_loop():
            self.win._rescue_count = 5
            self.win._rebuild_tray_menu()
            QTimer.singleShot(0, inner.quit)

        outer, inner = QEventLoop(), QEventLoop()
        seen = []

        def item_opens_a_window():                              # a tray item's own call, one loop deeper
            QTimer.singleShot(0, in_the_windows_loop)
            inner.exec()
            seen.append(self.tray_menus())
            outer.quit()

        QTimer.singleShot(0, item_opens_a_window)
        outer.exec()
        self.assertGreater(seen[0], before)                      # the old ones are still there for it
        self.win._rebuild_tray_menu()
        _settle()
        self.assertEqual(self.tray_menus(), before)


class PopupMenuTests(MenuTestCase):
    def _open(self, show) -> None:
        """Open a menu that runs its own loop, look at it, close it."""
        def close():
            menu = QApplication.activePopupWidget()
            self.assertIsInstance(menu, QMenu)
            menu.close()
        QTimer.singleShot(0, close)
        show()

    def test_twenty_openings_leave_no_menu_behind(self):
        entry = [(_entry(1), "idle"), (_entry(2), "idle")]
        exec_menus = {
            "tools": self.win._show_tools_menu,
            "account": lambda: self.win._show_account_menu("Work"),
            "language": self.win._show_language_menu,
        }
        popups = {
            "theme": lambda: self.win._on_change_color("Work"),
            "recent": lambda: self.win._recent_activity_menu(entry, QPoint(0, 0), []),
            "window": lambda: self.win._show_window_move_menu(self.win._snapshots[1], [(_entry(1), False)], QPoint(0, 0)),
        }
        before = sum(isinstance(w, QMenu) for w in app.allWidgets())
        for name, show in {**exec_menus, **popups}.items():
            with self.subTest(name):
                for _ in range(20):
                    if name in exec_menus:
                        self._open(show)
                    else:
                        show()
                        QApplication.activePopupWidget().close()
                    _settle()
                self.assertEqual(sum(isinstance(w, QMenu) for w in app.allWidgets()), before)

    def test_the_menu_lives_until_its_item_has_run(self):
        """The item opens a window with its own event loop: the menu is freed only after it."""
        alive = []

        def opens_a_window():
            loop = QEventLoop()
            QTimer.singleShot(0, loop.quit)
            loop.exec()
            alive.append(len(self.win.findChildren(QMenu)))

        self.win._open_palette = opens_a_window

        def choose():
            menu = QApplication.activePopupWidget()
            menu.setActiveAction(menu.actions()[0])
            QApplication.sendEvent(menu, _return_key())
        QTimer.singleShot(0, choose)
        self.win._show_tools_menu()
        self.assertEqual(len(alive), 1)
        self.assertGreater(alive[0], 0)
        _settle()
        self.assertEqual(self.win.findChildren(QMenu), [])


def _return_key():
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    return QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)


if __name__ == "__main__":
    unittest.main()
