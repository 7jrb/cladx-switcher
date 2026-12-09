// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// Compact Obsidian Ember toggle: champagne when on.
Item {
    id: t
    property bool checked: false
    signal toggled(bool value)
    implicitWidth: 44; implicitHeight: 24
    Rectangle {
        anchors.fill: parent; radius: height / 2
        color: t.checked ? Qt.rgba(0.85, 0.72, 0.54, 0.28) : "#1A1718"
        border.width: 1; border.color: t.checked ? Theme.champagne : Qt.rgba(1, 0.9, 0.8, 0.18)
        Behavior on color { ColorAnimation { duration: Theme.medium } }
        Behavior on border.color { ColorAnimation { duration: Theme.medium } }
    }
    Rectangle {
        width: parent.height - 6; height: width; radius: width / 2; y: 3
        // "on" sits at the reading end: left in Arabic (RTL), right in English (LTR)
        readonly property bool rtl: Qt.application.layoutDirection === Qt.RightToLeft
        x: t.checked === rtl ? 3 : parent.width - width - 3
        color: t.checked ? "#F1D3A0" : "#8F877D"
        Behavior on x { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
        Behavior on color { ColorAnimation { duration: Theme.medium } }
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: t.toggled(!t.checked) }
}
