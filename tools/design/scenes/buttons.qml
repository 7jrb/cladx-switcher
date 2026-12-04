import QtQuick
import Studio
// Mirrors assets/brand/sheets/buttons.png 1:1 (sheet coordinates). Text is shown as placeholder bars
// exactly like the sheet, so the comparison measures shape / colour / light — not copy.
Rectangle {
    color: "#0A0809"
    GlassButton { x: 84; y: 82; width: 396; height: 96; kind: "primary"; icon: "relay"; placeholder: 140 }
    GlassButton { x: 521; y: 82; width: 392; height: 96; kind: "primary"; icon: "relay"; placeholder: 140; forceHover: true }
    GlassButton { x: 956; y: 90; width: 340; height: 82; kind: "primary"; icon: "relay"; placeholder: 124; forcePressed: true }
    GlassButton { x: 1338; y: 90; width: 352; height: 82; kind: "primary"; icon: "relay"; placeholder: 124; enabledState: false }
    GlassButton { x: 84; y: 235; width: 396; height: 98; icon: "refresh"; placeholder: 130 }
    GlassButton { x: 521; y: 235; width: 392; height: 98; icon: "refresh"; placeholder: 130; forceHover: true }
    GlassButton { x: 956; y: 242; width: 340; height: 84; icon: "refresh"; placeholder: 118; forcePressed: true }
    GlassButton { x: 1338; y: 242; width: 352; height: 84; icon: "refresh"; placeholder: 118; enabledState: false }
    GlassButton { x: 268; y: 390; width: 132; height: 120; icon: "dots" ; square: true }
    GlassButton { x: 556; y: 390; width: 134; height: 120; icon: "dots" ; square: true; forceHover: true }
    GlassButton { x: 843; y: 390; width: 132; height: 120; icon: "dots" ; square: true; forcePressed: true }
    GlassButton { x: 1121; y: 388; width: 134; height: 122; icon: "dots" ; square: true; enabledState: false }
    Pill { x: 87; y: 563; width: 292; height: 86; placeholder: 105; dot: "#B8B4B0" }
    Pill { x: 417; y: 563; width: 292; height: 86; placeholder: 105; dot: Theme.warnA; glowDot: true }
    Pill { x: 748; y: 563; width: 284; height: 86; placeholder: 105; dot: Theme.okA; glowDot: true }
    Pill { x: 1070; y: 563; width: 286; height: 86; placeholder: 105; icon: "lock" }
    Pill { x: 1395; y: 563; width: 290; height: 86; placeholder: 105; icon: "lock-open" }
    Chip { x: 103; y: 714; width: 410; height: 96; placeholder: 125; pct: 92 }
    Chip { x: 565; y: 714; width: 410; height: 96; placeholder: 125; pct: 64 }
    Chip { x: 1026; y: 714; width: 412; height: 96; placeholder: 125; pct: 18 }
    GlassButton { x: 1507; y: 708; width: 155; height: 107; icon: "refresh"; square: true }
}
