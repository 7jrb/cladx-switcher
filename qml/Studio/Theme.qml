// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
pragma Singleton
import QtQuick

// Obsidian Ember tokens, sampled from the Codex sheets (assets/brand/*). Change values here only.
QtObject {
    // surfaces (obsidian, warm-tinted blacks)
    readonly property color canvas: "#0B090B"
    readonly property color glassTop: "#1A1718"
    readonly property color glassMid: "#131113"
    readonly property color glassBottom: "#0E0C0E"
    readonly property color well: "#0C0A0C"
    readonly property color rim: Qt.rgba(1, 0.95, 0.88, 0.10)
    readonly property color rimHover: Qt.rgba(1, 0.95, 0.88, 0.20)
    readonly property color rimLight: Qt.rgba(1, 0.78, 0.60, 0.45)   // lit top edge of glass
    readonly property color rimBest: Qt.rgba(0.85, 0.72, 0.54, 0.50)

    // ink
    readonly property color ink: "#F6EEDF"
    readonly property color inkSoft: "#E8DDCB"
    readonly property color inkMuted: "#8F877D"
    readonly property color inkFaint: "#5E5750"

    // ember (action) + champagne (identity)
    readonly property color emberTop: "#A5563A"
    readonly property color emberBottom: "#6E3220"
    readonly property color emberRim: "#E97851"
    readonly property color emberGlow: Qt.rgba(0.93, 0.45, 0.25, 0.40)
    readonly property color champagne: "#D8B98A"

    // quota (same thresholds as the sheet: green < 40, amber < 80, red >= 80)
    readonly property color okA: "#52DB43";   readonly property color okB: "#2EB82A"
    readonly property color warnA: "#FFAA2E"; readonly property color warnB: "#EF8A1A"
    readonly property color dangerA: "#F44E38"; readonly property color dangerB: "#DB352A"
    readonly property color track: "#37383D"
    readonly property color trackHi: "#4A4B50"
    function quotaA(p) { return p >= 80 ? dangerA : p >= 40 ? warnA : okA }
    function quotaB(p) { return p >= 80 ? dangerB : p >= 40 ? warnB : okB }

    // shape + type + motion
    readonly property int rCard: 22
    readonly property int rButton: 14
    readonly property int rTile: 16
    // the compact account card: everything one account says, in about a third of the old height
    readonly property int cardH: 182
    readonly property int cardMinW: 330
    // the app font (studio_ui.apply_brand_font): thmanyah sans when installed, else Segoe UI
    readonly property string display: Qt.application.font.family
    readonly property string text: Qt.application.font.family
    // motion: set from studio.motion (app switch + Windows "Animation effects"); 0 ms = instant
    property bool motion: true
    readonly property int fast: motion ? 120 : 0
    readonly property int medium: motion ? 220 : 0
    readonly property int slow: motion ? 600 : 0
    readonly property int intro: motion ? 520 : 0       // a card arriving
    readonly property int stagger: motion ? 70 : 0      // gap between cards arriving
    readonly property int fill: motion ? 1100 : 0       // a ring filling up
}
