// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// Status pill (closed / background / open / protected / isolated). Colours from sheets/buttons.png.
Item {
    id: p
    property string text: ""
    property real placeholder: 0
    property color dot: "transparent"   // hollow ring
    property bool glowDot: false
    property string icon: ""            // e.g. "lock", "lock-open"
    readonly property bool hasDot: dot != Qt.color("transparent")
    implicitHeight: 40
    // measured from the parts, not from the row: the label's width follows the pill's width
    implicitWidth: 44 + (p.text !== "" ? fitMetrics.advanceWidth + 1 : -row.spacing)
        + (p.hasDot ? Math.round(implicitHeight * 0.44) + row.spacing : 0)
        + (p.icon !== "" ? Math.round(implicitHeight * 0.5) + row.spacing : 0)
        + (p.placeholder > 0 ? p.placeholder + row.spacing : 0)
    readonly property string frameName: p.glowDot && p.dot === Theme.okA ? "pill_green" : p.glowDot && p.dot === Theme.warnA ? "pill_amber" : p.icon !== "" ? "pill_warm" : "pill"
    // a state change (closed -> open) cross-fades the tint and sends one ring out of the dot
    property bool ready: false
    property color lastDot: "transparent"
    Component.onCompleted: { lastDot = dot; ready = true }
    // dot and glowDot change one after the other in an update: look once both have settled
    function checkPing() {
        if (ready && Theme.motion && hasDot && glowDot && !Qt.colorEqual(dot, lastDot)) dotPing.restart()
        lastDot = dot
    }
    onDotChanged: Qt.callLater(checkPing)
    onGlowDotChanged: Qt.callLater(checkPing)
    Repeater {
        model: ["pill", "pill_green", "pill_amber", "pill_warm"]
        Frame {
            anchors.fill: parent; name: modelData
            opacity: p.frameName === modelData ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
        }
    }
    Row {
        id: row; anchors.centerIn: parent; spacing: Math.round(p.height * 0.4); layoutDirection: Qt.LeftToRight
        Item {
            visible: p.hasDot; width: Math.round(p.height * 0.44); height: width; anchors.verticalCenter: parent.verticalCenter
            Rectangle { id: ring; anchors.fill: parent; radius: width / 2; color: "transparent"; border.width: Math.max(2, width * 0.17); border.color: p.dot
                        Behavior on border.color { ColorAnimation { duration: Theme.medium } } }
            Rectangle {     // the one-off ring a state change sends out
                id: wave; anchors.centerIn: ring; width: ring.width; height: width; radius: width / 2
                color: "transparent"; border.width: 1.5; border.color: p.dot; opacity: 0
            }
            ParallelAnimation {
                id: dotPing
                NumberAnimation { target: wave; property: "width"; from: ring.width; to: ring.width * 3; duration: Theme.slow; easing.type: Easing.OutCubic }
                NumberAnimation { target: wave; property: "opacity"; from: 0.8; to: 0; duration: Theme.slow; easing.type: Easing.OutCubic }
            }
            Repeater {   // halo
                model: p.glowDot ? [1.9, 1.45] : []
                Rectangle { anchors.centerIn: ring; width: ring.width * modelData; height: width; radius: width / 2; z: -1
                            color: Qt.rgba(p.dot.r, p.dot.g, p.dot.b, modelData > 1.6 ? 0.10 : 0.18) }
            }
        }
        Icon { visible: p.icon !== ""; name: p.icon; size: Math.round(p.height * 0.5); color: "#EFE6D8"; anchors.verticalCenter: parent.verticalCenter }
        Rectangle { visible: p.placeholder > 0; width: p.placeholder; height: Math.max(2, p.height * 0.06); radius: height / 2; color: "#EFE6D8"; anchors.verticalCenter: parent.verticalCenter }
        FadeText {
            id: label
            visible: p.text !== ""; color: Theme.inkSoft; font.weight: Font.DemiBold; font.family: Theme.text
            // what does not fit even at the smallest size is cut through TextMetrics, not elide (see CutText)
            text: p.text === "" ? "" : smallest.elidedText.replace(/\u200d/g, "")
            anchors.verticalCenter: parent.verticalCenter
            // long translations (de / ru) shrink a little, then elide, instead of running past the pill
            readonly property real room: p.width - 28
                - (p.hasDot ? Math.round(p.height * 0.44) + row.spacing : 0)
                - (p.icon !== "" ? Math.round(p.height * 0.5) + row.spacing : 0)
                - (p.placeholder > 0 ? p.placeholder + row.spacing : 0)
            font.pixelSize: Math.round(p.height * 0.33)
            width: Math.max(0, Math.min(fitMetrics.advanceWidth + 1, room))
            fontSizeMode: Text.HorizontalFit
            minimumPixelSize: Math.round(p.height * 0.27)
            TextMetrics { id: fitMetrics; font: label.font; text: p.text }     // the whole wording, so the pill's width never waits on the cut
            TextMetrics { id: smallest; font.family: label.font.family; font.weight: label.font.weight
                          font.pixelSize: label.minimumPixelSize; text: p.text
                          elide: Text.ElideRight; elideWidth: Math.max(1, label.room) }
        }
    }
}
