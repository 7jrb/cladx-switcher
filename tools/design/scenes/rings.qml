import QtQuick
import Studio
Rectangle {
    color: Theme.canvas
    Repeater {
        model: [0, 10, 25, 35, 45, 57, 64, 75, 82, 88, 92, 100]
        Ring { x: 15 + (index % 4) * 156.3; y: 15 + Math.floor(index / 4) * 188.5; width: 136; height: 136; pct: modelData; label: "5h" }
    }
}
