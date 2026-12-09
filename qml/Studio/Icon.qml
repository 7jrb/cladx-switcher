// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick

// Lucide-style SVG icon tinted with `color` (qml_icons.IconProvider: CPU tinting, any renderer).
Image {
    id: i
    property string name
    property color color: "#E8DDCB"
    property real size: 20
    width: size; height: size
    sourceSize: Qt.size(Math.ceil(size * 2), Math.ceil(size * 2))
    source: name ? "image://icons/" + name + "/" + String(color).replace("#", "") : ""
    smooth: true; mipmap: true
    asynchronous: false
}
