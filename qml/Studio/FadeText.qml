// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick
import Studio

// A Text whose new wording eases in (fade + a short slide) instead of jumping: the banner's best
// account and the footer status. The first text and any text with motion off show at once.
Text {
    id: t
    property bool ready: false
    Component.onCompleted: ready = true
    onTextChanged: if (ready && Theme.motion) swap.restart()
    transform: Translate { id: shift }
    ParallelAnimation {
        id: swap
        NumberAnimation { target: t; property: "opacity"; from: 0; to: 1; duration: Theme.medium + 40; easing.type: Easing.OutCubic }
        NumberAnimation { target: shift; property: "y"; from: 5; to: 0; duration: Theme.medium + 40; easing.type: Easing.OutCubic }
    }
}
