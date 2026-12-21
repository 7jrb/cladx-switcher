// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// One account, compact. `acc` is the plain object built by studio_quick.snapshot_to_view().
//
//   [icon] ● Name              [plan]   │  12
//          Open · best now              │  days of plan
//   5h ▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬  62%  renews in 2 h
//   7d ▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬  21%  renews in 3 d
//   ✦ Use it before the plan ends: 79% left
//   [        Go to the window        ] [⋯]
//
// The countdown is the one loud thing: how long the plan lasts, tinted when it stops soon.
Item {
    id: card
    property var acc: ({})
    readonly property bool best: !!acc.best
    readonly property var rings: acc.rings || []
    readonly property color accent: acc.color || "#9AA3B5"
    signal openClicked()
    signal moreClicked()
    signal signInClicked()
    implicitWidth: 395; implicitHeight: Theme.cardH
    property bool animateIn: false     // first appearance only: rise + fade in, after `delay` ms
    property int delay: 0
    property string ringCaption: ""     // kept for callers; the bars say "%" themselves
    property var memory: null          // shared {key/label: pct} so the bars glide between refreshes

    HoverHandler { id: hover }
    opacity: animateIn ? 0 : 1
    transform: [
        Translate { id: rise; y: (card.animateIn ? 16 : 0) + (hover.hovered ? -3 : 0)
                    Behavior on y { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } } }
    ]
    Component.onCompleted: if (animateIn) arrive.start()
    SequentialAnimation {
        id: arrive
        PauseAnimation { duration: card.delay }
        ParallelAnimation {
            NumberAnimation { target: card; property: "opacity"; to: 1; duration: Theme.intro; easing.type: Easing.OutCubic }
            NumberAnimation { target: rise; property: "y"; to: 0; duration: Theme.intro; easing.type: Easing.OutCubic }
        }
        ScriptAction { script: { rise.y = Qt.binding(() => hover.hovered ? -3 : 0) } }
    }
    Rectangle {        // soft ember glow under the card while hovered
        anchors.fill: parent; anchors.margins: -3; radius: Theme.rCard + 3; z: -1
        color: "transparent"; border.width: 3; border.color: Theme.emberGlow
        opacity: hover.hovered ? 0.45 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
    }
    Repeater {         // body: the card frames (normal / best / hover), cross-faded
        model: ["card", "card_best", "card_hover"]
        Frame {
            anchors.fill: parent; fit: "unit"; name: modelData
            opacity: (card.best ? "card_best" : hover.hovered ? "card_hover" : "card") === modelData ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
        }
    }

    Item {
        id: inner
        anchors.fill: parent; anchors.margins: 16; anchors.topMargin: 14; anchors.bottomMargin: 14

        // ---- identity -------------------------------------------------------------------------
        Item {
            id: avatar
            anchors { right: parent.right; top: parent.top }
            width: 40; height: 40
            Image {
                visible: !!card.acc.icon
                anchors.fill: parent
                source: card.acc.icon || ""; sourceSize: Qt.size(80, 80); smooth: true; mipmap: true
            }
            Frame {
                visible: !card.acc.icon
                anchors.fill: parent
                name: card.best ? "avatar_gold" : card.accent.r > 0.7 && card.accent.g < 0.5 ? "avatar_ember" : "avatar_silver"
            }
        }
        Item {         // the plan countdown, on the far side of the name
            id: countdown
            anchors { left: parent.left; top: parent.top }
            width: Math.max(bigDays.implicitWidth, daysCaption.implicitWidth) + 14; height: 40
            readonly property bool warn: !!card.acc.subCountWarn
            readonly property bool known: (card.acc.subDays === undefined ? -1 : card.acc.subDays) >= 0
            Rectangle {
                anchors.fill: parent; radius: 10
                color: countdown.warn ? Qt.rgba(1, 0.67, 0.18, 0.10) : Qt.rgba(1, 0.92, 0.84, 0.035)
                border.width: 1
                border.color: countdown.warn ? Qt.rgba(1, 0.67, 0.18, 0.45) : Qt.rgba(1, 0.92, 0.84, 0.08)
            }
            Text {
                id: bigDays
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 1 }
                text: card.acc.subBig || "—"
                color: countdown.warn ? Theme.warnA : countdown.known ? Theme.ink : Theme.inkFaint
                font.pixelSize: /[^0-9—]/.test(text) ? 16 : 20      // "5 س", "37m": letters hang below the digits
                font.weight: Font.DemiBold; font.family: Theme.display
            }
            Text {
                id: daysCaption
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 3 }
                text: card.acc.subCaption || ""
                color: countdown.warn ? Theme.warnA : Theme.inkMuted; font.pixelSize: 10
            }
            MouseArea {       // the full sentence (date included) after a short hover
                anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton
                onContainsMouseChanged: if (containsMouse && card.acc.subText) countTip.restart()
                                        else { countTip.stop(); if (typeof studio !== "undefined") studio.hideTip() }
            }
            Timer { id: countTip; interval: 450
                    onTriggered: { const p = countdown.mapToGlobal(countdown.width / 2, countdown.height + 4)
                                   studio.showTip(card.acc.subText, p.x, p.y) } }
        }
        Column {
            id: header
            anchors { right: avatar.left; rightMargin: 12; left: countdown.right; leftMargin: 10; verticalCenter: avatar.verticalCenter }
            spacing: 3
            Row {
                anchors.right: parent.right; spacing: 7; layoutDirection: Qt.RightToLeft
                Rectangle { width: 9; height: 9; radius: 4.5; color: card.accent; anchors.verticalCenter: parent.verticalCenter }
                CutText {
                    full: card.acc.name || ""; color: Theme.ink
                    font.pixelSize: 15; font.weight: Font.DemiBold; font.family: Theme.display
                    cut: Text.ElideMiddle
                    width: Math.min(fullWidth, header.width - 16 - (plan.visible ? plan.width + 7 : 0))
                }
                Rectangle {
                    id: plan
                    visible: !!card.acc.plan
                    anchors.verticalCenter: parent.verticalCenter
                    width: planText.implicitWidth + 12; height: 18; radius: 9
                    color: "transparent"; border.width: 1; border.color: Qt.rgba(0.85, 0.73, 0.54, 0.35)
                    Text { id: planText; anchors.centerIn: parent; text: card.acc.plan || ""
                           color: Theme.champagne; font.pixelSize: 10; font.weight: Font.DemiBold }
                }
            }
            Row {
                anchors.right: parent.right; spacing: 6; layoutDirection: Qt.RightToLeft
                Rectangle {
                    width: 7; height: 7; radius: 3.5; anchors.verticalCenter: parent.verticalCenter
                    color: card.acc.running ? (card.acc.windows > 0 ? Theme.okA : Theme.warnA) : "#8F877D"
                }
                Text { text: card.acc.stateText || ""; color: Theme.inkMuted; font.pixelSize: 12 }
                Text {
                    visible: !!card.acc.bestTag
                    text: card.acc.bestTag || ""; color: Theme.champagne; font.pixelSize: 12; font.weight: Font.DemiBold
                }
            }
        }

        // ---- usage ------------------------------------------------------------------------------
        Column {
            id: bars
            anchors { top: avatar.bottom; topMargin: 12; left: parent.left; right: parent.right }
            spacing: 4
            visible: card.rings.length > 0
            Repeater {
                model: card.rings.slice(0, 2)
                QuotaBar {
                    readonly property string memKey: (card.acc.key || "") + "/" + modelData.label
                    width: bars.width
                    label: modelData.label; pct: modelData.pct; reset: modelData.reset || ""
                    from: card.memory && card.memory[memKey] !== undefined ? card.memory[memKey]
                          : card.animateIn ? 0 : modelData.pct
                    delay: card.animateIn ? card.delay + Theme.intro * 0.4 : 0
                    Component.onCompleted: if (card.memory) card.memory[memKey] = modelData.pct
                }
            }
        }
        Text {         // no usage yet: the reason, in the bars' place
            visible: card.rings.length === 0
            anchors { top: avatar.bottom; topMargin: 12; left: parent.left; right: parent.right }
            height: 40
            text: card.acc.hint || ""; wrapMode: Text.WordWrap; maximumLineCount: 2   // not cut with Qt's elide (see CutText)
            horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
            color: card.acc.hintWarn ? "#F0B45A" : Theme.inkMuted; font.pixelSize: 12
        }

        // ---- one line: why it is on top, or what needs you -------------------------------------
        Row {
            id: note
            anchors { bottom: actions.top; bottomMargin: 8; right: parent.right }
            width: parent.width; spacing: 6; layoutDirection: Qt.RightToLeft
            readonly property string text: card.acc.priority || (card.acc.loginWarn ? card.acc.login : "")
                                           || card.acc.subLine || (card.acc.subDays < 0 ? card.acc.subText : "") || ""
            readonly property bool urgent: !!card.acc.priority
            visible: text !== ""
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                size: 13; name: note.urgent ? "sparkle" : "clock"
                color: note.urgent ? Theme.emberRim : card.acc.loginWarn ? Theme.warnA : card.acc.subLine ? Theme.inkMuted : Theme.inkFaint
            }
            CutText {
                width: note.width - 19
                full: note.text; font.pixelSize: 12
                color: note.urgent ? "#F2A88F" : card.acc.loginWarn ? Theme.warnA : card.acc.subLine ? Theme.inkMuted : Theme.inkFaint
            }
        }

        // ---- actions ----------------------------------------------------------------------------
        Row {
            id: actions
            anchors { bottom: parent.bottom; left: parent.left; right: parent.right }
            spacing: 8; layoutDirection: Qt.RightToLeft
            readonly property bool needsSignIn: !card.acc.isMain && (!card.acc.signedIn || card.acc.authExpired === true)
            GlassButton {
                kind: "primary"; height: 36; icon: "relay"
                text: card.acc.openLabel || ""
                width: actions.width - 8 - 46 - (actions.needsSignIn ? 8 + signIn.width : 0)
                onClicked: card.openClicked()
            }
            GlassButton { id: signIn; visible: actions.needsSignIn; height: 36; width: 112; icon: "link"
                          text: card.acc.signInLabel || ""; onClicked: card.signInClicked() }
            GlassButton { square: true; icon: "dots"; width: 46; height: 36; tip: card.acc.moreTip || ""; onClicked: card.moreClicked() }
        }
    }
}
