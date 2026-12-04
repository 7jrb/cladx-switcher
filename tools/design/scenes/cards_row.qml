import QtQuick
import Studio
// three real cards (live components, real text) side by side, as the app will show them
Rectangle {
    color: "#0B090B"
    Row {
        x: 24; y: 24; spacing: 24
        AccountCard { width: 395; height: 408; name: "Work"; email: "work@mail.com"; accent: "#E5484D"; p5: 88; p7: 92 }
        AccountCard { width: 395; height: 408; name: "Personal"; email: "me@mail.com"; accent: "#E0A040"; p5: 57; p7: 64 }
        AccountCard { width: 395; height: 408; name: "Dev"; email: "dev@mail.com"; accent: "#9AA3B5"; p5: 23; p7: 18; best: true }
    }
}
