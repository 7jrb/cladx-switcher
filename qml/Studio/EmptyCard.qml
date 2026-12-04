import QtQuick
import Studio

// Shown when only the main account exists: invites adding the second one.
Item {
    id: e
    property url art
    property string title: "أضف حسابك الثاني"
    property string body: "كل حساب يفتح بنسخة Claude Desktop الرسمية المعزولة، والرئيسي يبقى محمياً."
    property string button: "إضافة حساب"
    signal addClicked()
    Frame { anchors.fill: parent; fit: "unit"; name: "card" }
    Column {
        anchors.centerIn: parent; width: parent.width - 48; spacing: 12
        Image { anchors.horizontalCenter: parent.horizontalCenter; source: e.art; width: Math.min(parent.width, 260); height: width * 2 / 3
                fillMode: Image.PreserveAspectFit; sourceSize.width: 520; smooth: true; mipmap: true }
        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: e.title
               color: Theme.ink; font.pixelSize: 17; font.weight: Font.DemiBold; font.family: Theme.display }
        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
               text: e.body
               color: Theme.inkMuted; font.pixelSize: 13 }
        GlassButton { anchors.horizontalCenter: parent.horizontalCenter; kind: "primary"; icon: "plus"; text: e.button; height: 46; onClicked: e.addClicked() }
    }
}
