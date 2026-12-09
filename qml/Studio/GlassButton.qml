// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// Obsidian Ember button. The body is real Codex pixels: 9-slice frames cut from the component
// sheet by tools/design/slice.py (one per state), cross-faded on hover / press.
// kind: "primary" (copper glass) | "glass" (dark secondary). square: compact icon tile.
Item {
    id: b
    property string kind: "glass"
    property bool square: false
    property string text: ""
    property string icon: ""              // Icon name from qml/Studio/icons
    property real placeholder: 0          // design-sheet mode: a text bar of this width instead of text
    property bool enabledState: true
    property bool spinning: false         // rotates the icon (refresh in progress)
    property bool forceHover: false       // design comparison renders
    property bool forcePressed: false
    property string tip: ""               // its name, shown under it after a short hover (icon-only buttons)
    signal clicked()
    readonly property bool down: (ma.pressed || forcePressed) && enabledState
    readonly property bool hov: (ma.containsMouse || forceHover) && enabledState && !down
    readonly property string family: square ? "tile" : kind === "primary" ? "primary" : "glass"
    readonly property string state_: !enabledState ? "off" : down ? "pressed" : hov ? "hover" : "rest"
    readonly property color fg: !enabledState ? "#6E6A67" : "#F6EEDF"
    implicitHeight: 46
    implicitWidth: square ? implicitHeight * 1.1 : Math.max(implicitHeight, row.implicitWidth + 44)
    // press: sink to 95 %; release: spring back with a small overshoot
    scale: down ? 0.95 : 1
    Behavior on scale { NumberAnimation { duration: b.down ? Theme.fast : Theme.medium * 1.6
                                          easing.type: b.down ? Easing.OutCubic : Easing.OutBack; easing.overshoot: 2.2 } }

    Repeater {
        model: ["rest", "hover", "pressed", "off"]
        Frame {
            anchors.fill: parent
            name: b.family + (modelData === "rest" ? "" : "_" + modelData)
            opacity: b.state_ === modelData ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
        }
    }
    // click feedback: a soft flash inside, and an ember ring that spreads out and fades
    Rectangle {
        id: flash
        anchors.fill: parent; anchors.margins: 2; radius: Theme.rButton
        color: b.kind === "primary" ? "#FFE2CF" : "#F6EEDF"; opacity: 0
    }
    Rectangle {
        id: ping
        anchors.centerIn: parent; width: parent.width; height: parent.height; radius: Theme.rButton + 2
        color: "transparent"; border.width: 2; border.color: Theme.emberRim; opacity: 0
    }
    ParallelAnimation {
        id: clickFx
        NumberAnimation { target: flash; property: "opacity"; from: 0.16; to: 0; duration: Theme.slow * 0.6; easing.type: Easing.OutCubic }
        NumberAnimation { target: ping; property: "opacity"; from: 0.7; to: 0; duration: Theme.slow * 0.8; easing.type: Easing.OutCubic }
        NumberAnimation { target: ping; property: "width"; from: b.width; to: b.width + 22; duration: Theme.slow * 0.8; easing.type: Easing.OutCubic }
        NumberAnimation { target: ping; property: "height"; from: b.height; to: b.height + 22; duration: Theme.slow * 0.8; easing.type: Easing.OutCubic }
    }
    Row {
        id: row
        anchors.centerIn: parent; spacing: Math.round(b.height * 0.36); layoutDirection: Qt.RightToLeft
        Icon {
            id: ic
            visible: b.icon !== ""; name: b.icon; color: b.fg; size: Math.round(b.height * 0.5); anchors.verticalCenter: parent.verticalCenter
            RotationAnimation on rotation { running: b.spinning; loops: Animation.Infinite; from: 0; to: 360; duration: 900
                                            onRunningChanged: if (!running) ic.rotation = 0 }
        }
        Text { visible: b.text !== ""; text: b.text; color: b.fg; font.pixelSize: Math.round(b.height * 0.32); font.weight: Font.DemiBold; font.family: Theme.text; anchors.verticalCenter: parent.verticalCenter }
        Rectangle { visible: b.placeholder > 0; width: b.placeholder; height: Math.max(2, b.height * 0.06); radius: height / 2; color: b.fg; anchors.verticalCenter: parent.verticalCenter }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; enabled: b.enabledState; cursorShape: Qt.PointingHandCursor
                onClicked: { b.hideTip(); if (Theme.motion) clickFx.restart(); b.clicked() }
                onContainsMouseChanged: if (containsMouse && b.tip !== "") tipTimer.restart(); else b.hideTip() }
    Timer { id: tipTimer; interval: 550
            onTriggered: if (ma.containsMouse && typeof studio !== "undefined") {
                const p = b.mapToGlobal(b.width / 2, b.height + 4); studio.showTip(b.tip, p.x, p.y) } }
    function hideTip() { tipTimer.stop(); if (b.tip !== "" && typeof studio !== "undefined") studio.hideTip() }
}
