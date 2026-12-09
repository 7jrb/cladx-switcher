// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// Shown when only the main account exists: invites adding the second one.
Item {
    id: e
    property url art
    property string title: "أضف حسابك الثاني"
    property string body: "كل حساب يفتح بنسخة Claude Desktop الرسمية المعزولة، والرئيسي يبقى محمياً."
    property string button: "إضافة حساب"
    signal addClicked()
    property bool animateIn: false     // arrives like an account card: rise + fade, after `delay` ms
    property int delay: 0

    HoverHandler { id: hover }
    opacity: animateIn ? 0 : 1
    transform: Translate { id: rise; y: (e.animateIn ? 26 : 0) + (hover.hovered ? -5 : 0)
                           Behavior on y { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } } }
    Component.onCompleted: if (animateIn) arrive.start()
    SequentialAnimation {
        id: arrive
        PauseAnimation { duration: e.delay }
        ParallelAnimation {
            NumberAnimation { target: e; property: "opacity"; to: 1; duration: Theme.intro; easing.type: Easing.OutCubic }
            NumberAnimation { target: rise; property: "y"; to: 0; duration: Theme.intro; easing.type: Easing.OutBack; easing.overshoot: 1.2 }
        }
        ScriptAction { script: { rise.y = Qt.binding(() => hover.hovered ? -5 : 0) } }
    }
    Rectangle {        // the same soft ember glow as an account card while hovered
        anchors.fill: parent; anchors.margins: -3; radius: Theme.rCard + 3; z: -1
        color: "transparent"; border.width: 3; border.color: Theme.emberGlow
        opacity: hover.hovered ? 0.55 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
    }
    Frame { anchors.fill: parent; fit: "unit"; name: "card" }
    Column {
        anchors.centerIn: parent; width: parent.width - 48; spacing: 12
        Image { anchors.horizontalCenter: parent.horizontalCenter; source: e.art; width: Math.min(parent.width, 260); height: width * 2 / 3
                fillMode: Image.PreserveAspectFit; sourceSize.width: 520; smooth: true; mipmap: true }
        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: e.title
               color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold; font.family: Theme.display }
        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
               text: e.body
               color: Theme.inkMuted; font.pixelSize: 13 }
        GlassButton { anchors.horizontalCenter: parent.horizontalCenter; kind: "primary"; icon: "plus"; text: e.button; height: 46; onClicked: e.addClicked() }
    }
}
