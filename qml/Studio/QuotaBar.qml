// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// One usage window on a compact card: its name, a slim bar of what is used, the number, and when it
// renews. Plain rectangles (no Canvas): cheap, and clipped like everything else by the scrolling grid.
Item {
    id: bar
    property string label: "5h"
    property real pct: 0
    property string reset: ""           // "renews in 2 h" — empty once the window has renewed
    property real from: pct             // where the fill starts on creation (0 = fill up, old value = glide)
    property int delay: 0
    property real shown: from
    Behavior on shown { NumberAnimation { duration: Theme.fill; easing.type: Easing.OutQuart } }
    Timer { interval: Math.max(1, bar.delay); running: true; onTriggered: bar.shown = Qt.binding(() => bar.pct) }
    implicitHeight: 18

    Text {
        id: name
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        width: 24
        text: bar.label; color: Theme.inkMuted; font.pixelSize: 11; font.weight: Font.DemiBold
        horizontalAlignment: Text.AlignRight
    }
    Rectangle {
        id: track
        anchors { right: name.left; rightMargin: 8; left: number.right; leftMargin: 8; verticalCenter: parent.verticalCenter }
        height: 6; radius: 3; color: Theme.track
        Rectangle {                     // fills from the reading edge (right in Arabic, left in English)
            anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
            width: Math.max(bar.shown > 0.4 ? height : 0, parent.width * Math.min(bar.shown, 100) / 100)
            radius: 3
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: Theme.quotaB(bar.shown) }
                GradientStop { position: 1; color: Theme.quotaA(bar.shown) }
            }
        }
    }
    Text {
        id: number
        anchors { left: when.right; leftMargin: 8; verticalCenter: parent.verticalCenter }
        width: 34
        text: Math.round(bar.pct) + "%"; color: Theme.ink; font.pixelSize: 12; font.weight: Font.DemiBold
        horizontalAlignment: Text.AlignLeft
    }
    Text {
        id: when
        anchors { left: parent.left; verticalCenter: parent.verticalCenter }
        width: Math.min(implicitWidth, bar.width * 0.36)
        text: bar.reset; color: Theme.inkFaint; font.pixelSize: 11; elide: Text.ElideRight
    }
}
