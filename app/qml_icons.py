# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""`image://icons/<name>/<color>` for QML: tints the white SVGs in qml/Studio/icons on the CPU.

Works with every Qt Quick backend (including the low-memory software renderer, which has no
shader effects), and each tinted size is cached by Qt's pixmap cache.
"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer

import paths

ICON_DIR = paths.RESOURCES / "qml" / "Studio" / "icons"


@lru_cache(maxsize=64)
def _svg(name: str) -> str:
    path = ICON_DIR / f"{name}.svg"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


class IconProvider(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, icon_id: str, size: QSize, requested: QSize) -> QPixmap:
        name, _, color = icon_id.partition("/")
        color = "#" + color.lstrip("#") if color else "#FFFFFF"
        w = requested.width() if requested.width() > 0 else 48
        h = requested.height() if requested.height() > 0 else w
        pix = QPixmap(w, h)
        pix.fill(Qt.GlobalColor.transparent)
        src = _svg(name)
        if src:
            data = src.replace("#FFFFFF", color).replace("#ffffff", color)
            renderer = QSvgRenderer(QByteArray(data.encode("utf-8")))
            p = QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            renderer.render(p)
            p.end()
        if size is not None:
            size.setWidth(w)
            size.setHeight(h)
        return pix


def install(engine) -> None:
    engine.addImageProvider("icons", IconProvider())
