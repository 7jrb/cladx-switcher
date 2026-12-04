import QtQuick
import QtQuick.Shapes
import Studio

// Quota ring: thick round-capped arc from 12 o'clock, clockwise, glowing in its own colour.
// The glow is stacked translucent strokes (no shader effects), so it renders identically with the
// low-memory software renderer.
Item {
    id: root
    property real pct: 0
    property string label: "5h"
    property real stroke: Math.round(width * 0.097)
    property real from: pct            // where the arc starts on creation (0 = fill up, old value = glide)
    property int delay: 0              // wait before moving (cards arriving one after another)
    property real shown: from
    Behavior on shown { NumberAnimation { duration: Theme.fill; easing.type: Easing.OutQuart } }
    Timer { interval: Math.max(1, root.delay); running: true; onTriggered: root.shown = Qt.binding(() => root.pct) }
    readonly property color cA: Theme.quotaA(shown)      // colour follows the moving arc
    readonly property color cB: Theme.quotaB(shown)
    readonly property real r: width / 2 - stroke / 2 - 1   // sheet: stroke ≈ 9.6% of the diameter
    readonly property real sweep: 360 * Math.min(shown, 99.99) / 100
    implicitWidth: 128; implicitHeight: 128

    Shape {
        anchors.fill: parent
        ShapePath {
            strokeWidth: root.stroke; fillColor: "transparent"
            strokeGradient: LinearGradient { x1: root.width * 0.25; y1: 0; x2: root.width * 0.75; y2: root.height   // lit from top-left
                GradientStop { position: 0; color: "#3F4046" } GradientStop { position: 0.5; color: "#28292D" } GradientStop { position: 1; color: "#1F2024" } }
            PathAngleArc { centerX: root.width / 2; centerY: root.height / 2; radiusX: root.r; radiusY: root.r; startAngle: 0; sweepAngle: 360 }
        }
    }
    // glow: wide, faint strokes under the arc
    Repeater {
        model: [{ w: 2.6, a: 0.07 }, { w: 1.9, a: 0.12 }, { w: 1.4, a: 0.20 }]
        Shape {
            anchors.fill: parent; visible: root.shown > 0.4
            ShapePath {
                strokeWidth: root.stroke * modelData.w; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                strokeColor: Qt.rgba(root.cA.r, root.cA.g, root.cA.b, modelData.a)
                PathAngleArc { centerX: root.width / 2; centerY: root.height / 2; radiusX: root.r; radiusY: root.r; startAngle: -90; sweepAngle: root.sweep }
            }
        }
    }
    Shape {
        anchors.fill: parent; visible: root.shown > 0.4
        ShapePath {
            strokeWidth: root.stroke; fillColor: "transparent"; capStyle: ShapePath.RoundCap
            strokeGradient: LinearGradient {
                x1: root.width * 0.4; y1: 0; x2: root.width * 0.6; y2: root.height
                GradientStop { position: 0; color: Qt.lighter(root.cA, 1.15) }
                GradientStop { position: 0.45; color: root.cA }
                GradientStop { position: 1; color: root.cB }
            }
            PathAngleArc { centerX: root.width / 2; centerY: root.height / 2; radiusX: root.r; radiusY: root.r; startAngle: -90; sweepAngle: root.sweep }
        }
    }
    Column {
        anchors.centerIn: parent; spacing: -2
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: root.label; color: Theme.inkSoft; font.pixelSize: Math.round(root.width * 0.165); font.family: Theme.display }
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: Math.round(root.shown) + "%"; color: Theme.ink; font.pixelSize: Math.round(root.width * 0.235); font.weight: Font.DemiBold; font.family: Theme.display }
    }
}
