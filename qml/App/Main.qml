// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// Cladx Switcher — main window content (Obsidian Ember). Data and actions: `studio`
// (studio_quick.StudioBridge).
Rectangle {
    id: root
    color: Theme.canvas
    readonly property var accounts: studio.accounts
    // "add your second account" only when there is just one account, hidden ones counted
    readonly property var cards: accounts.length + studio.hiddenCount <= 1 ? accounts.concat([{ empty: true }]) : accounts
    // English mirrors the whole layout (anchors, rows, grid, text alignment)
    LayoutMirroring.enabled: !studio.rtl
    LayoutMirroring.childrenInherit: true
    // static text in the active language; reading studio.lang makes bindings refresh on a switch
    function t(s) { return studio.lang, studio.tr(s) }

    // ---- motion ----
    Binding { target: Theme; property: "motion"; value: studio.motion }
    // cards are rebuilt on every update, so they "arrive" only during the first second of the window
    // the opening reveal plays once per run; a view rebuilt after the tray (studio_quick) opens at once
    property bool introDone: !studio.motion || studio.introPlayed
    readonly property var ringMemory: ({})
    // cards live in a ListModel updated in place: an update changes the card that changed (rings glide
    // to the new value) instead of rebuilding every card on each refresh
    ListModel { id: cardModel }
    function syncCards() {
        const list = root.cards
        let same = cardModel.count === list.length
        for (let i = 0; same && i < list.length; i++)
            same = cardModel.get(i).key === (list[i].empty ? "__empty" : list[i].key)
        if (!same) {
            // a card whose key was not there before (an account just added) arrives like at start-up
            const known = {}
            for (let i = 0; i < cardModel.count; i++) known[cardModel.get(i).key] = true
            const first = cardModel.count === 0
            cardModel.clear()
            for (let i = 0; i < list.length; i++) {
                const key = list[i].empty ? "__empty" : list[i].key
                cardModel.append({ key: key, json: JSON.stringify(list[i]), fresh: !first && !known[key] })
            }
            return
        }
        for (let i = 0; i < list.length; i++) {
            const json = JSON.stringify(list[i])
            if (cardModel.get(i).json !== json) cardModel.setProperty(i, "json", json)
        }
    }
    onCardsChanged: syncCards()
    // a language switch mirrors the whole layout: let it settle in with a short fade, not a jump
    property string shownLang: ""
    readonly property string langNow: studio.lang
    onLangNowChanged: {
        if (shownLang !== "" && shownLang !== langNow && Theme.motion) langFade.restart()
        shownLang = langNow
    }
    NumberAnimation { id: langFade; targets: [header, banner, today, grid]; property: "opacity"; from: 0.25; to: 1
                      duration: Theme.medium + 60; easing.type: Easing.OutCubic }
    Component.onCompleted: { syncCards(); shownLang = studio.lang }
    Timer { running: !root.introDone && root.accounts.length > 0; interval: 900 + root.cards.length * Theme.stagger
            onTriggered: { root.introDone = true; studio.setIntroPlayed() } }

    // ---- header ----
    Item {
        id: header
        objectName: "header"
        anchors { top: parent.top; left: parent.left; right: parent.right; margins: 18; topMargin: 16 }
        height: 76
        // root.introDone, not studio.introPlayed: with motion off the intro never plays, so that flag
        // is never written and the header stayed invisible
        opacity: root.introDone ? 1 : 0
        transform: Translate { id: headerRise; y: root.introDone ? 0 : -14 }
        ParallelAnimation {
            running: !root.introDone
            NumberAnimation { target: header; property: "opacity"; to: 1; duration: Theme.intro; easing.type: Easing.OutCubic }
            NumberAnimation { target: headerRise; property: "y"; to: 0; duration: Theme.intro; easing.type: Easing.OutCubic }
        }
        // narrow windows: secondary actions collapse to icon tiles so the title never gets covered. Five
        // buttons (the language is in Settings, the floating bar in Tools) keep their words down to ~1120 px
        readonly property bool compact: width < (studio.updateText !== "" ? 1340 : 1120)   // the Update button needs ~220 px
        Frame { anchors.fill: parent; fit: "unit"; name: "header" }
        Image {
            id: emblem
            anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
            source: studio.asset("studio_emblem.png"); width: 50; height: 50
            sourceSize: Qt.size(100, 100); smooth: true; mipmap: true
        }
        Column {
            anchors { right: emblem.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
            spacing: 2
            Row {                                   // wordmark: always reads "Cladx Switcher"
                anchors.right: parent.right; spacing: 7; layoutDirection: Qt.LeftToRight
                LayoutMirroring.enabled: false
                Text { text: "Cladx"; color: "#F4E6D2"; font.pixelSize: 22; font.weight: Font.Bold
                       font.family: Theme.display; font.letterSpacing: 0.4 }
                Text { text: "Switcher"; color: Theme.champagne; font.pixelSize: 22; font.weight: Font.Light
                       font.family: Theme.display; font.letterSpacing: 0.4 }
            }
            Text { anchors.right: parent.right; color: "#B5AA9C"; font.pixelSize: 12
                   text: studio.claudeMissing ? root.t("تطبيق Claude Desktop غير مثبت")
                         : studio.version ? "Claude Desktop v" + studio.version : "Claude Desktop" }
        }
        Row {
            anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
            spacing: 10; layoutDirection: Qt.LeftToRight
            GlassButton {   // a newer version: stays until it is installed; one click downloads, checks and installs it
                // its label needs ~210 px more than the compact row: below that it is an icon tile like the rest
                readonly property bool wide: !header.compact || header.width >= 1220
                visible: studio.updateText !== ""
                kind: "primary"; height: 44; icon: studio.updateBusy ? "refresh" : "download"; spinning: studio.updateBusy
                square: !wide; width: wide ? implicitWidth : 50
                text: wide ? studio.updateText : ""; enabledState: !studio.updateBusy
                tip: wide ? root.t("ينزّل الإصدار الجديد من GitHub ويتحقق منه ويثبّته، ثم يفتح البرنامج من جديد. حساباتك وإعداداتك تبقى كما هي.")
                          : studio.updateText
                onClicked: studio.startUpdate() }
            GlassButton { kind: "primary"; icon: "plus"; text: root.t("إضافة حساب"); height: 44; onClicked: studio.addAccount() }
            GlassButton { icon: "search"; square: true; width: 50; height: 44; tip: root.t("أوامر سريعة  (Ctrl+K)")
                          onClicked: studio.palette() }
            GlassButton { icon: "sliders"; text: header.compact ? "" : root.t("أدوات")
                          tip: root.t("الإعدادات، حسابات ChatGPT، سجل الاستهلاك، التوكنز، البحث في المحادثات، التسخين، الشريط العائم…"); square: header.compact; width: header.compact ? 50 : implicitWidth; height: 44; onClicked: studio.toolsMenu() }
            GlassButton { icon: "clock"; text: header.compact ? "" : root.t("آخر نشاط"); tip: header.compact ? root.t("آخر نشاط") : root.t("الجلسات التي اشتغلت عليها مؤخراً، واضغط واحدة لتفتحها في حسابها")
                          square: header.compact; width: header.compact ? 50 : implicitWidth; height: 44; onClicked: studio.recentActivity() }
            GlassButton { icon: "relay"; text: root.t("نقل الجلسات"); height: 44; onClicked: studio.openRelay() }
            GlassButton { icon: "refresh"; tip: root.t("تحديث الاستهلاك")      // an icon: it spins while the usage is read
                          square: true; width: 50; height: 44; spinning: studio.refreshing
                          enabledState: !studio.refreshing; onClicked: studio.refresh() }
        }
    }

    // ---- best-account banner ----
    Item {
        id: banner
        objectName: "banner"
        readonly property bool updating: studio.claudeUpdateText !== ""
        anchors { top: header.bottom; topMargin: 12; left: parent.left; right: parent.right; leftMargin: 18; rightMargin: 18 }
        height: 58
        opacity: root.introDone ? 1 : 0
        transform: Translate { id: bannerRise; y: root.introDone ? 0 : -10 }
        SequentialAnimation {
            running: !root.introDone
            PauseAnimation { duration: Theme.stagger * 1.5 }
            ParallelAnimation {
                NumberAnimation { target: banner; property: "opacity"; to: 1; duration: Theme.intro; easing.type: Easing.OutCubic }
                NumberAnimation { target: bannerRise; property: "y"; to: 0; duration: Theme.intro; easing.type: Easing.OutCubic }
            }
        }
        Frame { anchors.fill: parent; fit: "unit"; name: "banner" }
        Image {
            id: shield
            anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
            source: studio.asset("vault_shield.png"); width: 30; height: 30; sourceSize: Qt.size(60, 60); smooth: true; mipmap: true
        }
        // no Claude Desktop on this PC: the banner says so and offers install / locate / search again
        Text {
            visible: studio.claudeMissing && !banner.updating
            anchors { right: shield.left; rightMargin: 10; left: claudeActions.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
            horizontalAlignment: Text.AlignRight; wrapMode: Text.WordWrap; maximumLineCount: 2   // not cut with Qt's elide (see CutText)
            text: root.t("تطبيق Claude Desktop غير مثبت على هذا الجهاز. كل حساب يفتح فيه، فثبّته أو حدّد مكانه.")
            color: "#F2C9A8"; font.pixelSize: 13; font.weight: Font.DemiBold; lineHeight: 1.1
        }
        Row {
            id: claudeActions
            visible: studio.claudeMissing && !banner.updating
            anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
            spacing: 10; layoutDirection: Qt.LeftToRight
            GlassButton { kind: "primary"; height: 40
                          icon: studio.claudeInstalling ? "refresh" : "download"; spinning: studio.claudeInstalling
                          text: studio.claudeInstalling ? root.t("جارٍ التثبيت…") : root.t("ثبّت Claude")
                          enabledState: !studio.claudeInstalling; onClicked: studio.installClaude() }
            GlassButton { icon: "folder"; text: root.t("حدّد مكانه"); height: 40; onClicked: studio.pickClaude() }
            GlassButton { icon: "refresh"; square: true; width: 44; height: 40; tip: root.t("ابحث مرة ثانية")
                          onClicked: studio.findClaude() }
        }
        // Claude Desktop is being updated: what is happening, and the way out while there is one
        Text {
            visible: banner.updating
            anchors { right: shield.left; rightMargin: 10; left: updateAction.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
            horizontalAlignment: Text.AlignRight; wrapMode: Text.WordWrap; maximumLineCount: 2   // not cut with Qt's elide (see CutText)
            text: studio.claudeUpdateText
            color: "#E9D6B5"; font.pixelSize: 13; font.weight: Font.DemiBold; lineHeight: 1.1
        }
        Row {
            id: updateAction
            visible: banner.updating
            anchors { left: parent.left; leftMargin: 20; verticalCenter: parent.verticalCenter }
            spacing: 10; layoutDirection: Qt.LeftToRight
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "refresh"; size: 18
                RotationAnimation on rotation { running: banner.updating && studio.motion; loops: Animation.Infinite; from: 0; to: 360; duration: 900 }
            }
            GlassButton { visible: studio.claudeUpdateAction !== ""; text: studio.claudeUpdateAction; height: 40
                          onClicked: studio.claudeUpdateAct() }
        }
        FadeText {          // a new best account eases in instead of jumping
            id: bestLine
            visible: !studio.claudeMissing && !banner.updating
            anchors { right: shield.left; rightMargin: 10; left: bannerActions.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
            horizontalAlignment: Text.AlignRight
            // cut through TextMetrics, not elide (see CutText)
            text: bestCut.elidedText.replace(/\u200d/g, ""); color: "#E9D6B5"; font.pixelSize: 13; font.weight: Font.DemiBold
            TextMetrics { id: bestCut; font: bestLine.font; text: studio.bestText; elide: Text.ElideRight
                          elideWidth: Math.max(1, bestLine.width) }
        }
        Row {
            id: bannerActions
            visible: !studio.claudeMissing && !banner.updating
            anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
            spacing: 14; layoutDirection: Qt.LeftToRight
            GlassButton {   // fades in when a better account appears; keeps its label while fading out
                id: bestBtn
                property string label: ""
                readonly property bool wanted: studio.bestButton !== ""
                Component.onCompleted: label = studio.bestButton
                Connections { target: studio; function onChanged() { if (studio.bestButton !== "") bestBtn.label = studio.bestButton } }
                opacity: wanted ? 1 : 0
                visible: opacity > 0.01; enabledState: wanted
                Behavior on opacity { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
                kind: "primary"; icon: "zap"; text: label; height: 40
                onClicked: studio.switchBest() }
            // "minimize the other windows" is a setting, not a choice made here: it lives in Settings > General
        }
    }

    // ---- today: recent sessions to drag onto a card, and what renews in the next 24 hours ----
    Item {
        id: today
        // a short window (a laptop screen) gives its height to the cards: this row is a shortcut,
        // everything in it is also in the relay window and on the cards
        readonly property bool wanted: root.accounts.length >= 2 && root.height >= 760
                                       && (studio.sessions.length > 0 || studio.resets.length > 0 || studio.summary !== "")
        anchors { top: banner.bottom; topMargin: wanted ? 10 : 0; left: parent.left; right: parent.right; leftMargin: 18; rightMargin: 18 }
        height: wanted ? 76 : 0
        visible: wanted
        Frame { anchors.fill: parent; fit: "unit"; name: "header" }       // quieter than the banner above it

        Item {                                      // sessions: drag one onto an account card
            id: sessBox
            anchors { right: parent.right; rightMargin: 16; top: parent.top; bottom: parent.bottom }
            width: Math.round(parent.width * 0.56)
            CutText {
                id: sessCap
                anchors { right: parent.right; left: parent.left; top: parent.top; topMargin: 8 }
                horizontalAlignment: Text.AlignRight
                full: studio.sessions.length ? root.t("اسحب جلسة إلى بطاقة حساب لنقلها، أو اضغطها لخيارات النقل")
                                             : root.t("لا جلسات Code حديثة")
                color: Theme.inkMuted; font.pixelSize: 11
            }
            Row {
                id: chips
                anchors { right: parent.right; left: parent.left; top: sessCap.bottom; topMargin: 7 }
                spacing: 8; layoutDirection: Qt.RightToLeft
                readonly property int fit: Math.max(1, Math.min(studio.sessions.length, Math.floor((width + 8) / 158)))
                readonly property int chipW: Math.min(230, Math.floor((width - 8 * (fit - 1)) / fit))
                Repeater {
                    model: studio.sessions.slice(0, chips.fit)
                    delegate: Rectangle {
                        id: chip
                        required property var modelData
                        width: chips.chipW; height: 30; radius: 15
                        color: chipArea.containsMouse ? Qt.rgba(1, 0.95, 0.88, 0.11) : Qt.rgba(1, 0.95, 0.88, 0.05)
                        border.color: chipArea.containsMouse ? Theme.rimHover : Theme.rim
                        opacity: dragging ? 0.35 : 1
                        Behavior on color { ColorAnimation { duration: Theme.fast } }
                        readonly property bool dragging: chipArea.drag.active
                        onDraggingChanged: {
                            if (dragging) { studio.hideTip(); studio.setDragging(true); dragProxy.Drag.active = true }
                            else { dragProxy.Drag.drop(); dragProxy.Drag.active = false; studio.setDragging(false) }
                        }
                        Rectangle { id: chipDot; width: 8; height: 8; radius: 4; color: chip.modelData.color
                                    anchors { right: parent.right; rightMargin: 11; verticalCenter: parent.verticalCenter } }
                        CutText {
                            anchors { right: chipDot.left; rightMargin: 7; left: parent.left; leftMargin: 11; verticalCenter: parent.verticalCenter }
                            horizontalAlignment: Text.AlignRight
                            full: chip.modelData.title; color: Theme.inkSoft; font.pixelSize: 12
                        }
                        MouseArea {
                            id: chipArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                            drag.target: dragProxy
                            drag.threshold: 6
                            onPressed: {
                                const p = chip.mapToItem(root, 0, 0)
                                dragProxy.x = p.x; dragProxy.y = p.y; dragProxy.width = chip.width
                                dragProxy.cli = chip.modelData.cli; dragProxy.title = chip.modelData.title
                                dragProxy.dot = chip.modelData.color
                            }
                            onClicked: studio.openSession(chip.modelData.cli)
                            onContainsMouseChanged: {
                                if (containsMouse && !pressed) {
                                    const p = chip.mapToGlobal(chip.width / 2, chip.height + 4)
                                    studio.showTip(chip.modelData.title + "\n" + chip.modelData.account, p.x, p.y)
                                } else studio.hideTip()
                            }
                        }
                    }
                }
            }
        }

        Rectangle {                                 // hairline between the two halves
            anchors { right: sessBox.left; rightMargin: 14; top: parent.top; bottom: parent.bottom; topMargin: 14; bottomMargin: 14 }
            width: 1; color: Theme.rim
        }

        Item {                                      // renewals in the next 24 hours
            id: timeBox
            anchors { left: parent.left; leftMargin: 18; right: sessBox.left; rightMargin: 30; top: parent.top; bottom: parent.bottom }
            CutText {
                id: leftCap
                anchors { right: parent.right; left: parent.left; top: parent.top; topMargin: 8 }
                horizontalAlignment: Text.AlignRight
                full: studio.summary !== "" ? studio.summary : root.t("التجديدات خلال 24 ساعة")
                color: "#E9D6B5"; font.pixelSize: 11; font.weight: Font.DemiBold
            }
            Item {
                id: track
                anchors { left: parent.left; right: parent.right; top: leftCap.bottom; topMargin: 21 }
                height: 4
                Rectangle { anchors.fill: parent; radius: 2; color: Theme.track; opacity: 0.8 }
                Repeater {
                    model: studio.resets
                    delegate: Item {
                        id: mark
                        required property var modelData
                        // time runs from "now" at the reading start: right in Arabic, left in English
                        x: (studio.rtl ? 1 - modelData.pos : modelData.pos) * track.width - width / 2
                        y: -7; width: 18; height: 18
                        Text {                      // which account, without hovering
                            visible: mark.modelData.named
                            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.top; bottomMargin: -2 }
                            text: mark.modelData.short; color: Theme.inkSoft; font.pixelSize: 10
                        }
                        Rectangle {
                            anchors.centerIn: parent
                            width: markArea.containsMouse ? 13 : 10; height: width; radius: width / 2
                            color: mark.modelData.color; border.color: Theme.canvas; border.width: 2
                            Behavior on width { NumberAnimation { duration: Theme.fast } }
                        }
                        MouseArea {
                            id: markArea
                            anchors.fill: parent; anchors.margins: -3
                            hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: studio.openAccount(mark.modelData.key)
                            onContainsMouseChanged: {
                                if (containsMouse) {
                                    const p = mark.mapToGlobal(mark.width / 2, mark.height + 4)
                                    studio.showTip(mark.modelData.tip, p.x, p.y)
                                } else studio.hideTip()
                            }
                        }
                    }
                }
            }
            Text { anchors { right: parent.right; top: track.bottom; topMargin: 8 }
                   text: root.t("الآن"); color: Theme.inkFaint; font.pixelSize: 10 }
            Text { anchors { horizontalCenter: track.horizontalCenter; top: track.bottom; topMargin: 8 }
                   text: studio.resets.length ? "12h" : root.t("لا تجديد خلال 24 ساعة"); color: Theme.inkFaint; font.pixelSize: 10 }
            Text { anchors { left: parent.left; top: track.bottom; topMargin: 8 }
                   text: "24h"; color: Theme.inkFaint; font.pixelSize: 10 }
        }
    }

    // ---- cards grid ----
    GridView {
        id: grid
        anchors { top: today.bottom; topMargin: 14; bottom: footer.top; bottomMargin: 8; left: parent.left; right: parent.right; leftMargin: 18; rightMargin: 18 }
        clip: true
        layoutDirection: Qt.RightToLeft
        readonly property int cols: Math.max(1, Math.min(4, Math.floor((width + 16) / (Theme.cardMinW + 16))))
        cellWidth: Math.floor(width / cols)
        cellHeight: Theme.cardH + 18
        model: cardModel
        boundsBehavior: Flickable.StopAtBounds
        // ended and free accounts set to "hidden" in Settings: how many, and a click shows them
        footer: Item {
            width: grid.width; height: studio.hiddenText !== "" ? 44 : 0
            visible: studio.hiddenText !== ""
            Row {
                anchors.centerIn: parent; spacing: 10; layoutDirection: Qt.RightToLeft     // mirrored for English
                Icon { name: "layers"; size: 14; color: Theme.inkFaint; anchors.verticalCenter: parent.verticalCenter }
                Text { text: studio.hiddenText; color: Theme.inkSoft; font.pixelSize: 12
                       anchors.verticalCenter: parent.verticalCenter }
                Rectangle {
                    width: showText.implicitWidth + 24; height: 26; radius: 13
                    anchors.verticalCenter: parent.verticalCenter
                    color: showArea.containsMouse ? Theme.glassTop : "transparent"
                    border.color: showArea.containsMouse ? Theme.rimBest : Theme.rim
                    Behavior on color { ColorAnimation { duration: Theme.fast } }
                    Text { id: showText; anchors.centerIn: parent; text: studio.hiddenButton
                           color: Theme.ink; font.pixelSize: 12; font.weight: Font.DemiBold }
                    MouseArea { id: showArea; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor; onClicked: studio.toggleInactive() }
                }
            }
        }
        delegate: Item {
            id: cell
            required property string key
            required property string json
            required property int index
            required property bool fresh
            width: grid.cellWidth; height: grid.cellHeight
            HoverHandler { id: cellHover }
            Loader {
                x: 8; y: 8; width: parent.width - 16; height: Theme.cardH      // room above for the hover lift and glow
                sourceComponent: cell.key === "__empty" ? emptyCard : accountCard
                readonly property var acc: JSON.parse(cell.json)
                readonly property int order: cell.index
                readonly property bool fresh: cell.fresh
                // an ended or free account: faded until the pointer is on it (studio_features.inactive_mode)
                opacity: acc.dim && !cellHover.hovered && !dropZone.containsDrag ? 0.5 : 1
                Behavior on opacity { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
            }
            DropArea {                               // a session chip dropped here moves to this account
                id: dropZone
                anchors.fill: parent
                keys: ["session"]
                enabled: cell.key !== "__empty"
                onDropped: drop => { drop.accept(); studio.dropSession(drop.source.cli, cell.key) }
            }
            Rectangle {
                x: 8; y: 8; width: parent.width - 16; height: Theme.cardH
                radius: Theme.rCard; color: Qt.rgba(0.04, 0.03, 0.04, 0.55)
                border.width: 3; border.color: Theme.emberRim
                opacity: dropZone.containsDrag ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.fast } }
                Rectangle {                          // below the middle: the dragged chip sits on the middle
                    anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 14 }
                    width: dropRow.implicitWidth + 32; height: 44; radius: 22
                    color: Theme.glassTop; border.color: Theme.emberRim
                    Row {
                        id: dropRow
                        anchors.centerIn: parent; spacing: 8
                        Icon { name: "relay"; size: 16; color: Theme.ink; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: root.t("أفلت هنا لنقلها"); color: Theme.ink; font.pixelSize: 13; font.weight: Font.DemiBold
                               anchors.verticalCenter: parent.verticalCenter }
                    }
                }
            }
            Rectangle {                              // a note about this card (a drop that moved nothing)
                id: cardNote
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 58 }
                width: Math.min(parent.width - 48, noteText.implicitWidth + 32); height: noteText.implicitHeight + 18
                radius: 14; color: Theme.glassTop; border.color: Theme.rimBest
                opacity: 0; visible: opacity > 0; z: 5
                Text { id: noteText; anchors.centerIn: parent; width: parent.width - 32
                       horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                       color: Theme.ink; font.pixelSize: 12 }
                SequentialAnimation {
                    id: noteShow
                    NumberAnimation { target: cardNote; property: "opacity"; to: 1; duration: Theme.fast }
                    PauseAnimation { duration: 3200 }
                    NumberAnimation { target: cardNote; property: "opacity"; to: 0; duration: Theme.medium }
                }
                Connections {
                    target: studio
                    function onCardNote(key, text) {
                        if (key !== cell.key) return
                        noteText.text = text
                        noteShow.restart()
                    }
                }
            }
        }
    }
    Component {
        id: accountCard
        AccountCard {
            acc: parent ? parent.acc : ({})
            animateIn: !root.introDone || (parent ? parent.fresh : false)
            delay: parent && parent.fresh && root.introDone ? 0 : (parent ? parent.order : 0) * Theme.stagger + Theme.stagger * 3
            memory: root.ringMemory
            ringCaption: root.t("مستخدم")
            onOpenClicked: studio.openAccount(acc.key)
            onMoreClicked: studio.moreMenu(acc.key)
            onSignInClicked: studio.signIn(acc.key)
        }
    }
    Component {
        id: emptyCard
        EmptyCard { art: studio.asset("empty_state.png"); onAddClicked: studio.addAccount()
                    animateIn: Theme.motion && (!root.introDone || (parent ? parent.fresh : false))
                    delay: root.introDone ? 0 : (parent ? parent.order : 0) * Theme.stagger + Theme.stagger * 3
                    title: root.t("أضف حسابك الثاني"); button: root.t("إضافة حساب")
                    body: root.t("كل حساب يُفتح في نسخة معزولة من Claude Desktop، ويبقى الرئيسي محمياً.") }
    }

    // the chip that follows the pointer while a session is dragged onto a card
    Rectangle {
        id: dragProxy
        property string cli: ""
        property string title: ""
        property color dot: Theme.inkMuted
        visible: Drag.active
        z: 100; height: 30; radius: 15
        color: Theme.glassTop; border.color: Theme.rimBest; border.width: 1
        Drag.keys: ["session"]
        Drag.hotSpot.x: width / 2; Drag.hotSpot.y: height / 2
        Rectangle { id: proxyDot; width: 8; height: 8; radius: 4; color: dragProxy.dot
                    anchors { right: parent.right; rightMargin: 11; verticalCenter: parent.verticalCenter } }
        CutText { anchors { right: proxyDot.left; rightMargin: 7; left: parent.left; leftMargin: 11; verticalCenter: parent.verticalCenter }
               horizontalAlignment: Text.AlignRight
               full: dragProxy.title; color: Theme.ink; font.pixelSize: 12; font.weight: Font.DemiBold }
    }

    // ---- footer ----
    Item {
        id: footer
        anchors { bottom: parent.bottom; left: parent.left; right: parent.right; margins: 18; bottomMargin: 12 }
        height: 20
        FadeText { anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                   text: studio.status; color: "#B5AA9C"; font.pixelSize: 12 }
        Row {
            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
            spacing: 6; layoutDirection: Qt.RightToLeft
            Icon { name: "shield"; size: 13; color: "#8A8074"; anchors.verticalCenter: parent.verticalCenter }
            Text { text: root.t("الرئيسي محمي  •  كل حساب معزول"); color: "#8A8074"; font.pixelSize: 12 }
        }
        Text {                                      // signature: opens Settings → About
            id: signature
            anchors.centerIn: parent
            text: "made by Tevad"; font.pixelSize: 11; font.letterSpacing: 0.3
            color: sigArea.containsMouse ? Theme.champagne : "#5E5750"
            Behavior on color { ColorAnimation { duration: 160 } }
            MouseArea { id: sigArea; anchors.fill: parent; anchors.margins: -4; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor; onClicked: studio.openAbout() }
        }
    }
}
