// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// Quota ring: thick round-capped arc from 12 o'clock, clockwise, glowing in its own colour.
// The glow is stacked translucent strokes (no shader effects), drawn on a Canvas so it renders and
// clips correctly with the low-memory software renderer.
Item {
    id: root
    property real pct: 0
    property string label: "5h"
    property string caption: ""         // what the number is ("used"), so it is never read as "left"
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

    // Drawn on a Canvas: the app uses the software renderer, which does not clip Shape items (render
    // nodes) to a scrolling parent, so rings of cards scrolled up out of the grid were drawn over the
    // header. A Canvas is an image, and images are clipped like everything else.
    readonly property int pad: Math.ceil(stroke * 0.8) + 2      // room for the glow outside the ring
    onShownChanged: art.requestPaint()
    onWidthChanged: art.requestPaint()
    Canvas {
        id: art
        x: -root.pad; y: -root.pad; width: root.width + 2 * root.pad; height: root.height + 2 * root.pad
        function rgba(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            const w = root.width, h = root.height, p = root.pad, cx = p + w / 2, cy = p + h / 2, s = root.stroke
            // track, lit from top-left
            let g = ctx.createLinearGradient(p + w * 0.25, p, p + w * 0.75, p + h)
            g.addColorStop(0, "#3F4046"); g.addColorStop(0.5, "#28292D"); g.addColorStop(1, "#1F2024")
            ctx.lineWidth = s; ctx.strokeStyle = g
            ctx.beginPath(); ctx.arc(cx, cy, root.r, 0, 2 * Math.PI, false); ctx.stroke()
            if (root.shown <= 0.4) return
            const a0 = -Math.PI / 2, a1 = a0 + root.sweep * Math.PI / 180
            ctx.lineCap = "round"
            // glow: wide, faint strokes under the arc
            for (const m of [{ w: 2.6, a: 0.07 }, { w: 1.9, a: 0.12 }, { w: 1.4, a: 0.20 }]) {
                ctx.lineWidth = s * m.w; ctx.strokeStyle = rgba(root.cA, m.a)
                ctx.beginPath(); ctx.arc(cx, cy, root.r, a0, a1, false); ctx.stroke()
            }
            g = ctx.createLinearGradient(p + w * 0.4, p, p + w * 0.6, p + h)
            g.addColorStop(0, Qt.lighter(root.cA, 1.15)); g.addColorStop(0.45, root.cA); g.addColorStop(1, root.cB)
            ctx.lineWidth = s; ctx.strokeStyle = g
            ctx.beginPath(); ctx.arc(cx, cy, root.r, a0, a1, false); ctx.stroke()
        }
    }
    Column {
        anchors.centerIn: parent; spacing: -2
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: root.label; color: Theme.inkSoft; font.pixelSize: Math.round(root.width * 0.165); font.family: Theme.display }
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: Math.round(root.shown) + "%"; color: Theme.ink; font.pixelSize: Math.round(root.width * 0.235); font.weight: Font.DemiBold; font.family: Theme.display }
        Text { anchors.horizontalCenter: parent.horizontalCenter; visible: root.caption !== ""; text: root.caption
               color: Theme.inkMuted; font.pixelSize: Math.max(10, Math.round(root.width * 0.095)) }
    }
}
