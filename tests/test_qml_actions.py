# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""What a click in the QML window calls runs once QML's own handler is over: a menu opened from inside
the handler of a card's button ended the whole app when the cards were built anew meanwhile."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from PySide6.QtCore import QObject, QUrl  # noqa: E402
from PySide6.QtQml import QQmlComponent, QQmlEngine  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import studio_quick  # noqa: E402

QML = b"""
import QtQuick
Item {
    id: root
    property bool inside: false
    signal go()
    onGo: { inside = true; studio.%s; inside = false }
}
"""
# what these only set or show in place; everything else can open a window or build the cards anew
AT_ONCE = {"setIntroPlayed", "setAutoMinimize", "showTip", "hideTip", "tr", "asset"}


class _Window(QObject):
    """Stands in for the main window: notes each call and whether QML's handler was still running."""

    def __init__(self):
        super().__init__()
        self.calls: list = []
        self.root = None
        self.claude = self.claude_updater = _Part(self, "")

    def note(self, name, args):
        self.calls.append((name, args, bool(self.root is not None and self.root.property("inside"))))

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **_k: self.note(name, args)


class _Part:
    def __init__(self, win, _name):
        self._win = win

    def __getattr__(self, name):
        return lambda *args, **_k: self._win.note(name, args)


class QmlActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.win = _Window()
        with mock.patch.object(studio_quick.studio_core, "get_studio_pref", return_value=True):
            self.bridge = studio_quick.StudioBridge(self.win)
        self.engine = QQmlEngine()
        self.engine.rootContext().setContextProperty("studio", self.bridge)

    def click(self, *calls: str) -> list:
        component = QQmlComponent(self.engine)
        component.setData(QML % "; studio.".join(calls).encode(), QUrl())
        root = component.create()
        self.assertIsNotNone(root, component.errorString())
        self.win.root = root
        self.win.calls.clear()
        root.metaObject().invokeMethod(root, "go")
        self.app.processEvents()
        self.win.root = None
        return list(self.win.calls)

    def test_every_action_waits_for_the_click_to_end(self):
        meta = self.bridge.metaObject()
        tried = 0
        for i in range(meta.methodOffset(), meta.methodCount()):
            method = meta.method(i)
            name = bytes(method.name()).decode()
            if method.methodType() != method.MethodType.Slot or name in AT_ONCE:
                continue
            args = ", ".join({"QString": "'x'", "bool": "true", "int": "1"}[bytes(t).decode()]
                             for t in (bytes(p) for p in method.parameterTypes()))
            with self.subTest(action=name):
                calls = self.click(f"{name}({args})")
                self.assertEqual(len(calls), 1)
                self.assertFalse(calls[0][2], "it ran inside QML's handler")
            tried += 1
        self.assertGreater(tried, 20)

    def test_they_run_in_the_order_they_were_called(self):
        calls = self.click("dropSession('c', 'k')", "setDragging(false)")
        self.assertEqual([(n, a) for n, a, _ in calls], [("_on_drop_session", ("c", "k")), ("set_dragging", (False,))])


if __name__ == "__main__":
    unittest.main()
