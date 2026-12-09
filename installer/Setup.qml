// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
// Cladx Switcher Setup — Obsidian Ember, same tokens as qml/Studio/Theme.qml.
import QtQuick
import QtQuick.Window

Window {
    id: win
    width: 760; height: 480
    visible: true
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.Window
    title: "Cladx Switcher Setup"

    // --- tokens ------------------------------------------------------------------------ //
    readonly property color ink: "#F6EEDF"
    readonly property color wordInk: "#F4E6D2"
    readonly property color muted: "#8F877D"
    readonly property color faint: "#5E5750"
    readonly property color champagne: "#D8B98A"
    readonly property color emberTop: "#A5563A"
    readonly property color emberBottom: "#6E3220"
    readonly property color emberRim: "#E97851"
    readonly property string page: setup.page

    // --- card -------------------------------------------------------------------------- //
    Rectangle {
        id: card
        anchors.fill: parent
        anchors.margins: 10
        radius: 22
        clip: true                          // keep the emblem glow inside the card
        border.color: Qt.rgba(1, 1, 1, 0.07)
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#1A1718" }
            GradientStop { position: 0.55; color: "#131113" }
            GradientStop { position: 1.0; color: "#0E0C0E" }
        }
        opacity: 0
        scale: 0.96
        Component.onCompleted: { opacity = 1; scale = 1 }
        Behavior on opacity { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: 520; easing.type: Easing.OutBack; easing.overshoot: 1.1 } }

        // lit top edge: ember into champagne, like the app's glass
        Rectangle {
            x: 40; width: parent.width - 80; height: 1.4; y: 0
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 0.25; color: Qt.rgba(0.91, 0.47, 0.32, 0.65) }
                GradientStop { position: 0.6; color: Qt.rgba(0.85, 0.73, 0.54, 0.4) }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }

        // warm glow behind the emblem (radial, breathing)
        Canvas {
            id: glow
            width: 360; height: 360
            x: 44 + 56 - width / 2; y: 118 + 56 - height / 2
            opacity: 0.6
            onPaint: {
                var c = getContext("2d"); c.reset();
                var g = c.createRadialGradient(width / 2, height / 2, 0, width / 2, height / 2, width / 2);
                g.addColorStop(0, "rgba(233,120,81,0.28)"); g.addColorStop(0.45, "rgba(233,120,81,0.09)");
                g.addColorStop(1, "rgba(233,120,81,0)");
                c.fillStyle = g; c.fillRect(0, 0, width, height);
            }
            SequentialAnimation on opacity {
                loops: Animation.Infinite
                NumberAnimation { to: 1.0; duration: 2600; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0.55; duration: 2600; easing.type: Easing.InOutSine }
            }
        }

        MouseArea {                         // drag the frameless window
            anchors.fill: parent
            property point start
            onPressed: (m) => start = Qt.point(m.x, m.y)
            onPositionChanged: (m) => { win.x += m.x - start.x; win.y += m.y - start.y }
        }

        // close
        Rectangle {
            id: closeBtn
            visible: page !== "progress"
            width: 32; height: 32; radius: 10
            anchors { top: parent.top; right: parent.right; margins: 14 }
            color: closeArea.containsMouse ? Qt.rgba(1, 1, 1, 0.07) : "transparent"
            Text { anchors.centerIn: parent; text: "✕"; color: muted; font.pixelSize: 13 }
            MouseArea { id: closeArea; anchors.fill: parent; hoverEnabled: true; onClicked: Qt.quit() }
        }

        // --- left: emblem and wordmark ------------------------------------------------- //
        Item {
            id: brand
            x: 44; y: 0; width: 250; height: parent.height

            Image {
                id: emblem
                source: emblemUrl
                width: 112; height: 112
                x: 0; y: 118
                smooth: true; mipmap: true
                fillMode: Image.PreserveAspectFit
                opacity: 0; scale: 0.8
                Component.onCompleted: { opacity = 1; scale = 1 }
                Behavior on opacity { NumberAnimation { duration: 600; easing.type: Easing.OutCubic } }
                Behavior on scale { NumberAnimation { duration: 800; easing.type: Easing.OutBack; easing.overshoot: 1.4 } }
            }
            Row {
                id: wordmark
                y: emblem.y + emblem.height + 26
                spacing: 9
                opacity: 0
                Component.onCompleted: opacity = 1
                Behavior on opacity { SequentialAnimation { PauseAnimation { duration: 220 } NumberAnimation { duration: 600 } } }
                Text { text: "Cladx"; color: wordInk; font.pixelSize: 30; font.weight: Font.Bold; font.letterSpacing: 0.4 }
                Text { text: "Switcher"; color: champagne; font.pixelSize: 30; font.weight: Font.Light; font.letterSpacing: 0.4 }
            }
            Text {
                y: wordmark.y + 46
                text: "Every Claude account. One switcher."
                color: muted; font.pixelSize: 14
            }
            Rectangle {                     // version chip
                y: wordmark.y + 82
                height: 24; radius: 12
                width: chip.implicitWidth + 22
                color: Qt.rgba(0.85, 0.73, 0.54, 0.08)
                border.color: Qt.rgba(0.85, 0.73, 0.54, 0.25)
                Text { id: chip; anchors.centerIn: parent; text: "v" + setup.version; color: champagne; font.pixelSize: 12; font.weight: Font.DemiBold }
            }
        }

        // divider
        Rectangle {
            x: 318; y: 56; width: 1; height: parent.height - 112
            gradient: Gradient {
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.08) }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }

        // --- right: pages -------------------------------------------------------------- //
        Item {
            id: pages
            x: 352; y: 56; width: parent.width - x - 44; height: parent.height - 112

            // shared page transition: fade + rise
            component Page: Item {
                property string name
                anchors.fill: parent
                readonly property bool active: win.page === name
                opacity: active ? 1 : 0
                visible: opacity > 0.01
                transform: Translate { y: active ? 0 : 14; Behavior on y { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } } }
                Behavior on opacity { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
            }

            component Primary: Rectangle {
                id: btn
                property string label
                signal clicked
                width: Math.max(150, lbl.implicitWidth + 56); height: 46; radius: 14
                gradient: Gradient {
                    GradientStop { position: 0.0; color: area.containsMouse ? "#B9623F" : emberTop }
                    GradientStop { position: 1.0; color: emberBottom }
                }
                border.color: Qt.rgba(0.91, 0.47, 0.32, area.containsMouse ? 0.9 : 0.55)
                scale: area.pressed ? 0.96 : 1
                Behavior on scale { NumberAnimation { duration: 160; easing.type: Easing.OutBack; easing.overshoot: 2 } }
                Rectangle { x: 14; width: parent.width - 28; height: 1; y: 1; color: Qt.rgba(1, 0.85, 0.75, 0.35) }
                Text { id: lbl; anchors.centerIn: parent; text: btn.label; color: "#FFF4EA"; font.pixelSize: 15; font.weight: Font.DemiBold }
                MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: btn.clicked() }
            }

            component Ghost: Rectangle {
                id: g
                property string label
                signal clicked
                width: gl.implicitWidth + 32; height: 46; radius: 14
                color: ga.containsMouse ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(1, 1, 1, 0.03)
                border.color: Qt.rgba(1, 1, 1, 0.09)
                scale: ga.pressed ? 0.96 : 1
                Behavior on scale { NumberAnimation { duration: 160 } }
                Text { id: gl; anchors.centerIn: parent; text: g.label; color: ink; font.pixelSize: 14 }
                MouseArea { id: ga; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: g.clicked() }
            }

            component Check: Row {
                id: ck
                property bool checked
                property string label
                signal toggled(bool on)
                spacing: 10
                Rectangle {
                    width: 20; height: 20; radius: 6
                    color: ck.checked ? emberRim : "transparent"
                    border.color: ck.checked ? emberRim : Qt.rgba(1, 1, 1, 0.22)
                    Behavior on color { ColorAnimation { duration: 160 } }
                    Text { anchors.centerIn: parent; text: "✓"; visible: ck.checked; color: "#1A1110"; font.pixelSize: 13; font.weight: Font.Bold }
                }
                Text { text: ck.label; color: ink; font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter }
                TapHandler { onTapped: ck.toggled(!ck.checked) }
            }

            // 1) welcome
            Page {
                name: "welcome"
                Column {
                    width: parent.width
                    spacing: 14
                    Text {
                        text: setup.existing ? "Update Cladx Switcher" : "Install Cladx Switcher"
                        color: ink; font.pixelSize: 26; font.weight: Font.DemiBold
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; lineHeight: 1.25
                        color: muted; font.pixelSize: 14
                        text: setup.existing
                              ? "Version " + setup.existing + " is installed. Updating keeps your accounts and settings exactly as they are."
                              : "Every Claude Desktop account side by side, every limit at a glance. Installs for you only, no admin rights needed."
                    }
                    Item { width: 1; height: 8 }

                    // options: folder + desktop shortcut
                    Rectangle {
                        width: parent.width; height: 118; radius: 16
                        color: Qt.rgba(1, 1, 1, 0.025)
                        border.color: Qt.rgba(1, 1, 1, 0.06)
                        Column {
                            anchors { fill: parent; margins: 16 }
                            spacing: 10
                            Text { text: "INSTALL FOLDER"; color: faint; font.pixelSize: 11; font.letterSpacing: 1.4; font.weight: Font.DemiBold }
                            Row {
                                spacing: 10; width: parent.width
                                Rectangle {
                                    width: parent.width - change.width - 10; height: 34; radius: 10
                                    color: Qt.rgba(0, 0, 0, 0.25); border.color: Qt.rgba(1, 1, 1, 0.07)
                                    Text {
                                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 12 }
                                        text: setup.target; color: ink; font.pixelSize: 13; elide: Text.ElideMiddle
                                    }
                                }
                                Rectangle {
                                    id: change
                                    width: 84; height: 34; radius: 10
                                    color: ca.containsMouse ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(1, 1, 1, 0.04)
                                    border.color: Qt.rgba(1, 1, 1, 0.08)
                                    Text { anchors.centerIn: parent; text: "Change"; color: ink; font.pixelSize: 13 }
                                    MouseArea { id: ca; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: setup.chooseFolder() }
                                }
                            }
                            Check { label: "Add a desktop shortcut"; checked: setup.desktop; onToggled: (on) => setup.setDesktop(on) }
                        }
                    }
                }
                Primary {
                    anchors { right: parent.right; bottom: parent.bottom }
                    label: setup.existing ? "Update" : "Install"
                    onClicked: setup.install()
                }
            }

            // 2) progress: a usage ring that fills
            Page {
                name: "progress"
                Item {
                    id: ringBox
                    width: 168; height: 168
                    anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 18 }
                    property real shown: setup.progress
                    Behavior on shown { NumberAnimation { duration: 380; easing.type: Easing.OutCubic } }
                    onShownChanged: ring.requestPaint()
                    Canvas {
                        id: ring
                        anchors.fill: parent
                        onPaint: {
                            var c = getContext("2d"); c.reset();
                            var r = width / 2 - 9, cx = width / 2, cy = height / 2;
                            c.lineWidth = 10; c.lineCap = "round";
                            c.strokeStyle = "rgba(255,255,255,0.06)";
                            c.beginPath(); c.arc(cx, cy, r, 0, Math.PI * 2); c.stroke();
                            var g = c.createLinearGradient(0, 0, width, height);
                            g.addColorStop(0, "#F4E6D2"); g.addColorStop(0.5, "#D8B98A"); g.addColorStop(1, "#E97851");
                            c.strokeStyle = g;
                            c.beginPath(); c.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.max(0.001, ringBox.shown)); c.stroke();
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        text: Math.round(ringBox.shown * 100) + "%"
                        color: ink; font.pixelSize: 34; font.weight: Font.DemiBold
                    }
                }
                Text {
                    anchors { horizontalCenter: parent.horizontalCenter; top: ringBox.bottom; topMargin: 26 }
                    text: setup.status; color: muted; font.pixelSize: 14
                }
            }

            // 3) done: the ring closes into a check mark
            Page {
                name: "done"
                Item {
                    id: doneBox
                    width: 120; height: 120
                    anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 6 }
                    property real draw: win.page === "done" ? 1 : 0
                    Behavior on draw { SequentialAnimation { PauseAnimation { duration: 160 } NumberAnimation { duration: 720; easing.type: Easing.OutCubic } } }
                    onDrawChanged: tick.requestPaint()
                    Rectangle {
                        anchors.fill: parent; radius: width / 2
                        color: Qt.rgba(0.91, 0.47, 0.32, 0.10)
                        border.color: Qt.rgba(0.91, 0.47, 0.32, 0.55); border.width: 1.5
                        scale: 0.85 + 0.15 * doneBox.draw
                    }
                    Canvas {
                        id: tick
                        anchors.fill: parent
                        onPaint: {
                            var c = getContext("2d"); c.reset();
                            var p = [[34, 62], [53, 80], [88, 44]];
                            var l1 = Math.hypot(19, 18), l2 = Math.hypot(35, 36), len = (l1 + l2) * doneBox.draw;
                            c.lineWidth = 7; c.lineCap = "round"; c.lineJoin = "round"; c.strokeStyle = "#F4E6D2";
                            c.beginPath(); c.moveTo(p[0][0], p[0][1]);
                            if (len <= l1) { c.lineTo(p[0][0] + 19 * len / l1, p[0][1] + 18 * len / l1) }
                            else { c.lineTo(p[1][0], p[1][1]); var t = (len - l1) / l2; c.lineTo(p[1][0] + 35 * t, p[1][1] - 36 * t) }
                            c.stroke();
                        }
                    }
                }
                Column {
                    id: doneText
                    anchors { horizontalCenter: parent.horizontalCenter; top: doneBox.bottom; topMargin: 22 }
                    spacing: 8
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Cladx Switcher is ready"; color: ink; font.pixelSize: 24; font.weight: Font.DemiBold }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Find it in the Start menu any time."; color: muted; font.pixelSize: 14 }
                }
                Check {
                    id: launchNow
                    anchors { horizontalCenter: parent.horizontalCenter; top: doneText.bottom; topMargin: 22 }
                    label: "Open Cladx Switcher now"; checked: true
                    visible: !setup.updating                // the Update button: the app opens again by itself
                    onToggled: (on) => checked = on
                }
                Primary {
                    id: finishBtn
                    anchors { right: parent.right; bottom: parent.bottom }
                    label: "Finish"
                    visible: !setup.updating
                    onClicked: setup.finish(launchNow.checked)
                }
            }

            // 4) error
            Page {
                name: "error"
                Column {
                    width: parent.width; spacing: 14
                    Text { text: "Setup could not finish"; color: ink; font.pixelSize: 24; font.weight: Font.DemiBold }
                    Text { width: parent.width; wrapMode: Text.WordWrap; lineHeight: 1.25; text: setup.error; color: "#F0A68A"; font.pixelSize: 14 }
                    Text { width: parent.width; wrapMode: Text.WordWrap; lineHeight: 1.25; color: muted; font.pixelSize: 14
                           text: "Nothing of your accounts or settings was changed." }
                }
                Row {
                    anchors { right: parent.right; bottom: parent.bottom }
                    spacing: 10
                    Ghost { label: "Close"; onClicked: Qt.quit() }
                    Primary { label: "Try again"; onClicked: setup.retry() }
                }
            }
        }
    }
}
