// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// Floating-bar chip: glowing dot + name + percent. Colours from sheets/buttons.png.
Item {
    id: c
    property string name: ""
    property real placeholder: 0
    property real pct: 0
    property color dot: Theme.quotaA(pct)
    signal clicked()
    implicitHeight: 38
    implicitWidth: row.implicitWidth + 40
    Frame { anchors.fill: parent; name: "chip"; opacity: ma.containsMouse ? 1 : 0.94 }
    Row {
        id: row; anchors.centerIn: parent; spacing: Math.round(c.height * 0.45); layoutDirection: Qt.LeftToRight
        Item {
            width: Math.round(c.height * 0.36); height: width; anchors.verticalCenter: parent.verticalCenter
            Rectangle { id: d; anchors.fill: parent; radius: width / 2; color: c.dot }
            Repeater {   // halo
                model: [2.1, 1.5]
                Rectangle { anchors.centerIn: d; width: d.width * modelData; height: width; radius: width / 2; z: -1
                            color: Qt.rgba(c.dot.r, c.dot.g, c.dot.b, modelData > 1.8 ? 0.10 : 0.20) }
            }
        }
        Rectangle { visible: c.placeholder > 0; width: c.placeholder; height: Math.max(2, c.height * 0.06); radius: height / 2; color: "#EFE6D8"; anchors.verticalCenter: parent.verticalCenter }
        Text { visible: c.name !== ""; text: c.name; color: Theme.inkSoft; font.pixelSize: Math.round(c.height * 0.34); font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
        Text { text: Math.round(c.pct) + "%"; color: Theme.ink; font.pixelSize: Math.round(c.height * 0.5); font.family: Theme.display; anchors.verticalCenter: parent.verticalCenter }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: c.clicked() }
}
