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
    Frame {
        anchors.fill: parent
        name: p.glowDot && p.dot === Theme.okA ? "pill_green" : p.glowDot && p.dot === Theme.warnA ? "pill_amber" : p.icon !== "" ? "pill_warm" : "pill"
    }
    Row {
        id: row; anchors.centerIn: parent; spacing: Math.round(p.height * 0.4); layoutDirection: Qt.LeftToRight
        Item {
            visible: p.hasDot; width: Math.round(p.height * 0.44); height: width; anchors.verticalCenter: parent.verticalCenter
            Rectangle { id: ring; anchors.fill: parent; radius: width / 2; color: "transparent"; border.width: Math.max(2, width * 0.17); border.color: p.dot }
            Repeater {   // halo
                model: p.glowDot ? [1.9, 1.45] : []
                Rectangle { anchors.centerIn: ring; width: ring.width * modelData; height: width; radius: width / 2; z: -1
                            color: Qt.rgba(p.dot.r, p.dot.g, p.dot.b, modelData > 1.6 ? 0.10 : 0.18) }
            }
        }
        Icon { visible: p.icon !== ""; name: p.icon; size: Math.round(p.height * 0.5); color: "#EFE6D8"; anchors.verticalCenter: parent.verticalCenter }
        Rectangle { visible: p.placeholder > 0; width: p.placeholder; height: Math.max(2, p.height * 0.06); radius: height / 2; color: "#EFE6D8"; anchors.verticalCenter: parent.verticalCenter }
        Text {
            id: label
            visible: p.text !== ""; text: p.text; color: Theme.inkSoft; font.weight: Font.DemiBold; font.family: Theme.text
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
            elide: Text.ElideRight
            TextMetrics { id: fitMetrics; font: label.font; text: label.text }
        }
    }
}
