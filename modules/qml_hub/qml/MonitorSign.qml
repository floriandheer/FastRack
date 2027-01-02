import QtQuick
import QtQuick.Window

// In the middle of a monitor for a few seconds: which one it is.
Window {
    id: sign
    required property var modelData
    signal closedAgain()
    objectName: "monitorSign"
    transientParent: null
    flags: Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    width: words.implicitWidth + 80; height: words.implicitHeight + 48
    x: modelData.x - width / 2; y: modelData.y - height / 2
    color: Theme.primary
    visible: true
    Column {
        id: words
        anchors.centerIn: parent
        spacing: 8
        Text { anchors.horizontalCenter: parent.horizontalCenter; textFormat: Text.PlainText; text: sign.modelData.name; color: Theme.onColor; font { pixelSize: 72; bold: true } }
        Text { anchors.horizontalCenter: parent.horizontalCenter; textFormat: Text.PlainText; text: sign.modelData.about; color: Theme.onColor; font.pixelSize: 18 }
        Text { anchors.horizontalCenter: parent.horizontalCenter; textFormat: Text.PlainText; text: sign.modelData.file; color: Theme.onColor; font { pixelSize: 22; bold: true } }
    }
    MouseArea { anchors.fill: parent; onClicked: sign.closedAgain() }
}
