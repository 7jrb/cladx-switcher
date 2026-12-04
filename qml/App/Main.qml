import QtQuick
import Studio

// Cladx Switcher — main window content (Obsidian Ember). Data and actions: `studio`
// (studio_quick.StudioBridge).
Rectangle {
    id: root
    color: Theme.canvas
    readonly property var accounts: studio.accounts
    readonly property var cards: accounts.length <= 1 ? accounts.concat([{ empty: true }]) : accounts
    // English mirrors the whole layout (anchors, rows, grid, text alignment)
    LayoutMirroring.enabled: !studio.rtl
    LayoutMirroring.childrenInherit: true
    // static text in the active language; reading studio.lang makes bindings refresh on a switch
    function t(s) { return studio.lang, studio.tr(s) }

    // ---- motion ----
    Binding { target: Theme; property: "motion"; value: studio.motion }
    // cards are rebuilt on every update, so they "arrive" only during the first second of the window
    property bool introDone: !studio.motion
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
            cardModel.clear()
            for (let i = 0; i < list.length; i++)
                cardModel.append({ key: list[i].empty ? "__empty" : list[i].key, json: JSON.stringify(list[i]) })
            return
        }
        for (let i = 0; i < list.length; i++) {
            const json = JSON.stringify(list[i])
            if (cardModel.get(i).json !== json) cardModel.setProperty(i, "json", json)
        }
    }
    onCardsChanged: syncCards()
    Component.onCompleted: syncCards()
    Timer { running: !root.introDone && root.accounts.length > 0; interval: 900 + root.cards.length * Theme.stagger
            onTriggered: root.introDone = true }

    // ---- header ----
    Item {
        id: header
        anchors { top: parent.top; left: parent.left; right: parent.right; margins: 18; topMargin: 16 }
        height: 76
        opacity: 0
        transform: Translate { id: headerRise; y: -14 }
        ParallelAnimation {
            running: true
            NumberAnimation { target: header; property: "opacity"; to: 1; duration: Theme.intro; easing.type: Easing.OutCubic }
            NumberAnimation { target: headerRise; property: "y"; to: 0; duration: Theme.intro; easing.type: Easing.OutCubic }
        }
        // narrow windows: secondary actions collapse to icon tiles so the title never gets covered
        readonly property bool compact: width < 1290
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
                   text: studio.version ? "Claude Desktop v" + studio.version
                                         : "Claude Desktop" }
        }
        Row {
            anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
            spacing: 10; layoutDirection: Qt.LeftToRight
            GlassButton { square: true; width: 50; height: 44; text: studio.langShort; onClicked: studio.toggleLanguage() }
            GlassButton { kind: "primary"; icon: "plus"; text: root.t("إضافة حساب"); height: 44; onClicked: studio.addAccount() }
            GlassButton { icon: "sliders"; text: header.compact ? "" : root.t("أدوات"); square: header.compact; width: header.compact ? 50 : implicitWidth; height: 44; onClicked: studio.toolsMenu() }
            GlassButton { icon: "layers"; text: header.compact ? "" : root.t("الشريط العائم"); square: header.compact; width: header.compact ? 50 : implicitWidth; height: 44; onClicked: studio.toggleFloating() }
            GlassButton { icon: "relay"; text: header.compact ? "" : root.t("نقل الجلسات"); square: header.compact; width: header.compact ? 50 : implicitWidth; height: 44; onClicked: studio.openRelay() }
            GlassButton { icon: "refresh"; text: root.t("تحديث الاستهلاك"); height: 44; spinning: studio.refreshing
                          enabledState: !studio.refreshing; onClicked: studio.refresh() }
        }
    }

    // ---- best-account banner ----
    Item {
        id: banner
        anchors { top: header.bottom; topMargin: 12; left: parent.left; right: parent.right; leftMargin: 18; rightMargin: 18 }
        height: 58
        opacity: 0
        transform: Translate { id: bannerRise; y: -10 }
        SequentialAnimation {
            running: true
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
        Text {
            anchors { right: shield.left; rightMargin: 10; left: bannerActions.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
            horizontalAlignment: Text.AlignRight; elide: Text.ElideRight
            text: studio.bestText; color: "#E9D6B5"; font.pixelSize: 13; font.weight: Font.DemiBold
        }
        Row {
            id: bannerActions
            anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
            spacing: 14; layoutDirection: Qt.LeftToRight
            GlassButton { visible: studio.bestButton !== ""; kind: "primary"; icon: "zap"; text: studio.bestButton; height: 40
                          onClicked: studio.switchBest() }
            Row {
                spacing: 8; anchors.verticalCenter: parent.verticalCenter; layoutDirection: Qt.LeftToRight
                Switch { checked: studio.autoMinimize; anchors.verticalCenter: parent.verticalCenter; onToggled: v => studio.setAutoMinimize(v) }
                Text { text: root.t("تصغير النوافذ الأخرى تلقائياً"); color: "#CFC4B6"; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
            }
        }
    }

    // ---- cards grid ----
    GridView {
        id: grid
        anchors { top: banner.bottom; topMargin: 14; bottom: footer.top; bottomMargin: 8; left: parent.left; right: parent.right; leftMargin: 18; rightMargin: 18 }
        clip: true
        layoutDirection: Qt.RightToLeft
        readonly property int cols: Math.max(1, Math.min(3, Math.floor((width + 16) / (340 + 16))))
        cellWidth: Math.floor(width / cols)
        cellHeight: 430 + 24
        model: cardModel
        boundsBehavior: Flickable.StopAtBounds
        delegate: Item {
            id: cell
            required property string key
            required property string json
            required property int index
            width: grid.cellWidth; height: grid.cellHeight
            Loader {
                x: 8; y: 10; width: parent.width - 16; height: 430      // room above for the hover lift and glow
                sourceComponent: cell.key === "__empty" ? emptyCard : accountCard
                readonly property var acc: JSON.parse(cell.json)
                readonly property int order: cell.index
            }
        }
    }
    Component {
        id: accountCard
        AccountCard {
            acc: parent ? parent.acc : ({})
            animateIn: !root.introDone
            delay: (parent ? parent.order : 0) * Theme.stagger + Theme.stagger * 3
            memory: root.ringMemory
            onOpenClicked: studio.openAccount(acc.key)
            onMoreClicked: studio.moreMenu(acc.key)
            onSignInClicked: studio.signIn(acc.key)
        }
    }
    Component {
        id: emptyCard
        EmptyCard { art: studio.asset("empty_state.png"); onAddClicked: studio.addAccount()
                    title: root.t("أضف حسابك الثاني"); button: root.t("إضافة حساب")
                    body: root.t("كل حساب يُفتح في نسخة معزولة من Claude Desktop، ويبقى الرئيسي محمياً.") }
    }

    // ---- footer ----
    Item {
        id: footer
        anchors { bottom: parent.bottom; left: parent.left; right: parent.right; margins: 18; bottomMargin: 12 }
        height: 20
        Text { anchors { right: parent.right; verticalCenter: parent.verticalCenter }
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
