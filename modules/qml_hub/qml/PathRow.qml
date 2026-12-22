import QtQuick

// A folder path: click opens it, right-click (Shift+Enter) copies it.
Rectangle {
    id: row
    property string label
    property string path
    property bool navigable: true
    property bool enabledLook: true
    property bool focused: false
    signal clicked()
    signal rightClicked()
    signal hinted(string text)
    width: parent ? parent.width : 0
    height: words.height + 8
    radius: 4
    color: area.containsMouse || focused ? Theme.hover : "transparent"
    border { width: focused ? 2 : 0; color: Theme.accent }
    Column {
        id: words
        x: 4; y: 4; width: parent.width - 8
        Text { text: row.label; color: "#8b949e"; font.pixelSize: 11 }
        Text { width: parent.width; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; text: row.path; color: Theme.accent; font.pixelSize: 12 }
    }
    MouseArea {
        id: area
        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onEntered: row.hinted("Click: open  \u00b7  Right-click: copy")
        onExited: row.hinted("")
        onClicked: m => m.button === Qt.RightButton ? row.rightClicked() : row.clicked()
    }
}
