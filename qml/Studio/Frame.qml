// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import "skin/skin.js" as Skin

// A frame cut from the clean Codex sheets (tools/design/slice.py): real Codex pixels, 9-sliced.
// The frame's face fills this item; its baked glow spills outside.
//   fit: "height" — scale so the face height matches (controls: rims keep exact proportions,
//                   only the middle stretches horizontally)
//   fit: "unit"   — fixed scale `unit` (surfaces: cards, header…), stretches in both directions
Item {
    id: f
    property string name
    property string fit: "height"
    property real unit: 1.0
    readonly property var g: Skin.frames[name]
    readonly property real s: !g ? 1 : fit === "height" ? height / g.faceH : unit
    BorderImage {
        visible: !!f.g
        source: f.g ? Qt.resolvedUrl("skin/" + f.name + ".png") : ""
        x: f.g ? -f.g.padX * f.s : 0
        y: f.g ? -f.g.padY * f.s : 0
        width: f.g ? f.width / f.s + 2 * f.g.padX : 0
        height: f.g ? f.height / f.s + 2 * f.g.padY : 0
        scale: f.s
        transformOrigin: Item.TopLeft
        border { left: f.g ? f.g.capX : 0; right: f.g ? f.g.capX : 0
                 top: f.g && f.fit === "unit" ? f.g.capY : 0; bottom: f.g && f.fit === "unit" ? f.g.capY : 0 }
        horizontalTileMode: BorderImage.Stretch
        verticalTileMode: BorderImage.Stretch
        smooth: true
    }
}
