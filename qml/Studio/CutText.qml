// Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
// SPDX-License-Identifier: GPL-3.0-only
import QtQuick

// One line cut with "…" where it does not fit, as `elide` does, without the invisible joiner Qt puts
// between an Arabic letter and the "…" (U+200D). The UI font has no such character, and looking for
// it makes Qt open every font on the PC (791 files here, about 30 MB that stays). TextMetrics cuts the
// same way and adds no joiner. `full` is the whole text, `cut` where it is cut, `fullWidth` its width.
Text {
    id: t
    property string full: ""
    property int cut: Text.ElideRight
    readonly property real fullWidth: metrics.advanceWidth
    TextMetrics {
        id: metrics
        font: t.font
        text: t.full
        elide: t.cut
        elideWidth: Math.max(1, t.width)
    }
    text: t.width > 0 ? metrics.elidedText.replace(/\u200d/g, "") : t.full
    elide: Text.ElideNone
}
