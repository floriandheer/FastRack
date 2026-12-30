import QtQuick
import QtQuick.Layouts

// What the keyboard is at in the list beside the strip, when that has no page in the hub: a tool with a window of its own, or a group.
Rectangle {
    id: page
    property var about: ({})
    signal pressed()
    color: Theme.bg
    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onWheel: event => event.accepted = true }
    RowLayout {
        x: 20; y: 20; height: 30; width: parent.width - 40
        spacing: 10
        Glyph { text: page.about.icon || ""; color: Theme.tint(page.about.color || Theme.muted); size: 22 }
        Text { objectName: "glanceTitle"; Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText; text: page.about.name || ""; color: Theme.fg; font { pixelSize: 22; bold: true } }
    }
    Column {
        anchors.centerIn: parent
        width: Math.min(560, parent.width - 40)
        spacing: 18
        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; lineHeight: 1.3; textFormat: Text.PlainText; text: page.about.says || ""; color: Theme.muted; font.pixelSize: 13 }
        FlatButton { objectName: "glanceGo"; anchors.horizontalCenter: parent.horizontalCenter; implicitWidth: 170; implicitHeight: 34; bold: true; base: Theme.green
                     text: page.about.button || ""; onClicked: page.pressed() }
    }
}
