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
    // compact like the account cards: the picture on the side, the words and the button beside it
    Image {
        id: pic
        anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
        source: e.art; height: parent.height - 36; width: Math.min(height * 1.5, parent.width * 0.38)
        fillMode: Image.PreserveAspectFit; sourceSize.width: 360; smooth: true; mipmap: true
    }
    Column {
        anchors { right: parent.right; rightMargin: 18; left: pic.right; leftMargin: 12; verticalCenter: parent.verticalCenter }
        spacing: 8
        CutText { width: parent.width; horizontalAlignment: Text.AlignRight; full: e.title
               color: Theme.ink; font.pixelSize: 15; font.weight: Font.DemiBold; font.family: Theme.display }
        Text { width: parent.width; horizontalAlignment: Text.AlignRight; wrapMode: Text.WordWrap
               maximumLineCount: 3      // not cut with Qt's elide (see CutText)
               text: e.body
               color: Theme.inkMuted; font.pixelSize: 12 }
        GlassButton { anchors.right: parent.right; kind: "primary"; icon: "plus"; text: e.button; height: 36; onClicked: e.addClicked() }
    }
}
