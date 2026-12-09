// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// One account. `acc` is the plain object built by studio_quick.snapshot_to_view().
Item {
    id: card
    property var acc: ({})
    readonly property bool best: !!acc.best
    readonly property var rings: acc.rings || []
    readonly property color accent: acc.color || "#9AA3B5"
    signal openClicked()
    signal moreClicked()
    signal signInClicked()
    implicitWidth: 395; implicitHeight: 430
    property bool animateIn: false     // first appearance only: rise + fade in, after `delay` ms
    property int delay: 0
    property string ringCaption: ""     // under each ring's number: "used"
    property var memory: null          // shared {key/label: pct} so rings glide between refreshes

    HoverHandler { id: hover }
    // arrive: rise 26 px, grow from 96 %, fade in. Hover: lift 5 px.
    opacity: animateIn ? 0 : 1
    transform: [
        Translate { id: rise; y: (card.animateIn ? 26 : 0) + (hover.hovered ? -5 : 0)
                    Behavior on y { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } } },
        Scale { id: grow; origin.x: card.width / 2; origin.y: card.height / 2
                xScale: card.animateIn ? 0.96 : 1; yScale: xScale }
    ]
    Component.onCompleted: if (animateIn) arrive.start()
    SequentialAnimation {
        id: arrive
        PauseAnimation { duration: card.delay }
        ParallelAnimation {
            NumberAnimation { target: card; property: "opacity"; to: 1; duration: Theme.intro; easing.type: Easing.OutCubic }
            NumberAnimation { target: rise; property: "y"; to: 0; duration: Theme.intro; easing.type: Easing.OutBack; easing.overshoot: 1.2 }
            NumberAnimation { target: grow; property: "xScale"; to: 1; duration: Theme.intro; easing.type: Easing.OutBack; easing.overshoot: 1.2 }
        }
        ScriptAction { script: { rise.y = Qt.binding(() => hover.hovered ? -5 : 0) } }
    }
    // soft ember glow under the card while hovered
    Rectangle {
        anchors.fill: parent; anchors.margins: -3; radius: Theme.rCard + 3; z: -1
        color: "transparent"; border.width: 3; border.color: Theme.emberGlow
        opacity: hover.hovered ? 0.55 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
    }
    // body: real Codex card frames (normal / best / hover), cross-faded
    Repeater {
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
        anchors.fill: parent; anchors.margins: 22; anchors.topMargin: 24; anchors.bottomMargin: 20

        Item {        // account icon: its themed Claude tile (same art as its taskbar icon); Main shows Claude's own
            id: avatar
            anchors { right: parent.right; top: parent.top }
            width: 64; height: 64
            Image {
                visible: !!card.acc.icon
                anchors.centerIn: parent; width: 58; height: 58
                source: card.acc.icon || ""; sourceSize: Qt.size(116, 116); smooth: true; mipmap: true
            }
            Frame {       // fallback when the theme art is missing
                visible: !card.acc.icon
                anchors.fill: parent
                name: card.best ? "avatar_gold" : card.accent.r > 0.7 && card.accent.g < 0.5 ? "avatar_ember" : "avatar_silver"
            }
        }
        Column {
            id: header
            anchors { right: avatar.left; rightMargin: 14; left: parent.left; verticalCenter: avatar.verticalCenter }
            spacing: 6
            Row {
                anchors.right: parent.right; spacing: 9; layoutDirection: Qt.RightToLeft
                Rectangle { width: 11; height: 11; radius: 5.5; color: card.accent; anchors.verticalCenter: parent.verticalCenter }
                Text { text: card.acc.name || ""; color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold; font.family: Theme.display
                       elide: Text.ElideMiddle; width: Math.min(implicitWidth, inner.width - avatar.width - 40) }
            }
            Text { anchors.right: parent.right; width: parent.width; horizontalAlignment: Text.AlignRight
                   text: card.acc.sub || ""; color: Theme.inkMuted; font.pixelSize: 13; elide: Text.ElideMiddle }
            Text {        // how long this account stays signed in (warns under 10 days)
                visible: !!card.acc.login
                anchors.right: parent.right; width: parent.width; horizontalAlignment: Text.AlignRight
                text: card.acc.login || ""; font.pixelSize: 12; elide: Text.ElideRight
                color: card.acc.loginWarn ? Theme.warnA : Theme.inkFaint
            }
            Text {        // when the plan renews or stops (warns when it stops within a few days)
                visible: !!card.acc.subText
                anchors.right: parent.right; width: parent.width; horizontalAlignment: Text.AlignRight
                text: card.acc.subText || ""; font.pixelSize: 12; elide: Text.ElideRight
                color: card.acc.subWarn ? Theme.warnA : Theme.inkFaint
            }
        }

        Row {
            id: pills
            // below the icon, or below the header when its extra lines (sign-in, plan) make it taller
            y: Math.max(avatar.y + avatar.height + 14, header.y + header.height + 12)
            anchors { left: parent.left; right: parent.right }
            spacing: 10; layoutDirection: Qt.RightToLeft
            Pill {
                width: (pills.width - 10) / 2; height: 36
                text: card.acc.stateText || ""
                dot: card.acc.running ? (card.acc.windows > 0 ? Theme.okA : Theme.warnA) : "#8F877D"
                glowDot: !!card.acc.running
            }
            Pill {
                visible: text !== ""
                width: (pills.width - 10) / 2; height: 36
                text: card.acc.pill2 || ""
                icon: card.acc.pill2Icon || ""
            }
        }

        // focal point: quota rings, or a clear message in the same slot
        Item {
            id: well
            anchors { top: pills.bottom; topMargin: 10; left: parent.left; right: parent.right; bottom: actions.top; bottomMargin: 10 }
            Row {
                visible: card.rings.length > 0
                anchors.centerIn: parent
                spacing: 10; layoutDirection: Qt.RightToLeft
                Repeater {
                    model: card.rings
                    Column {
                        spacing: 2
                        readonly property real d: Math.min(well.height - 20, (well.width - 10 * (card.rings.length - 1)) / Math.max(1, card.rings.length), 142)
                        Ring {
                            readonly property string memKey: (card.acc.key || "") + "/" + modelData.label
                            width: parent.d; height: parent.d; pct: modelData.pct; label: modelData.label; caption: card.ringCaption
                            from: card.memory && card.memory[memKey] !== undefined ? card.memory[memKey]
                                  : card.animateIn ? 0 : modelData.pct
                            delay: card.animateIn ? card.delay + Theme.intro * 0.4 : 0
                            Component.onCompleted: if (card.memory) card.memory[memKey] = modelData.pct
                        }
                        Text { width: parent.d; horizontalAlignment: Text.AlignHCenter; text: modelData.reset || ""
                               color: Theme.inkMuted; font.pixelSize: 11; elide: Text.ElideRight }
                    }
                }
            }
            Column {        // no rings yet: a quiet mark above the message, so the slot does not look broken
                visible: card.rings.length === 0
                anchors.centerIn: parent; width: parent.width - 24; spacing: 12
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 54; height: 54; radius: 27; color: Qt.rgba(1, 0.92, 0.84, 0.04)
                    border.width: 1; border.color: card.acc.hintWarn ? Qt.rgba(0.94, 0.71, 0.35, 0.45) : Qt.rgba(1, 0.92, 0.84, 0.10)
                    Icon { anchors.centerIn: parent; size: 24; name: card.acc.hintWarn ? "clock" : "chart"
                           color: card.acc.hintWarn ? "#F0B45A" : Theme.inkFaint }
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                    text: card.acc.hint || ""; color: card.acc.hintWarn ? "#F0B45A" : Theme.inkMuted; font.pixelSize: 13
                }
            }
        }

        Row {
            id: actions
            anchors { bottom: parent.bottom; left: parent.left; right: parent.right }
            spacing: 10; layoutDirection: Qt.RightToLeft
            readonly property bool needsSignIn: !card.acc.isMain && !card.acc.signedIn
            GlassButton {
                kind: "primary"; height: 46; icon: "relay"
                text: card.acc.openLabel || ""
                width: actions.width - 10 - 64 - (actions.needsSignIn ? 10 + signIn.width : 0)
                onClicked: card.openClicked()
            }
            GlassButton { id: signIn; visible: actions.needsSignIn; height: 46; width: 118; icon: "link"; text: card.acc.signInLabel || ""; onClicked: card.signInClicked() }
            GlassButton { square: true; icon: "dots"; width: 64; height: 46; tip: card.acc.moreTip || ""; onClicked: card.moreClicked() }
        }
    }
}
