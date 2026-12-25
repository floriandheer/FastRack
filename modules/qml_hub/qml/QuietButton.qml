import QtQuick

// A button without a box, for a line of them above a list: only words, until the mouse is on it or it is chosen.
Rectangle {
    id: button
    property string icon
    property string text
    property string hint
    property bool chosen: false
    property bool waiting: false            // an amber dot; the hint says what for
    property color ink: Theme.fg
    property point at                       // where the right-click was, in the window
    signal clicked()
    signal rightClicked()
    signal doubleClicked()
    signal hinted(string text)
    implicitWidth: words.x + words.implicitWidth + (waiting ? 14 : 0) + 8
    implicitHeight: 28; radius: 5
    color: chosen ? Theme.picked : area.containsMouse ? Theme.hover : "transparent"
    Glyph { id: mark; visible: button.icon !== ""; x: 8; anchors.verticalCenter: parent.verticalCenter; text: button.icon; color: Theme.dim; size: 13 }
    Text {
        id: words
        x: mark.visible ? mark.x + mark.width + 6 : 8
        width: Math.min(implicitWidth, button.width - x - (button.waiting ? 22 : 8))
        anchors.verticalCenter: parent.verticalCenter
        elide: Text.ElideRight; textFormat: Text.PlainText; text: button.text; color: button.ink; font.pixelSize: 13
    }
    Rectangle { visible: button.waiting; anchors { left: words.right; leftMargin: 7; verticalCenter: parent.verticalCenter } width: 7; height: 7; radius: 4; color: Theme.warning }
    MouseArea {
        id: area
        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onEntered: button.hinted(button.hint)
        onExited: button.hinted("")
        onClicked: m => { if (m.button === Qt.RightButton) { button.at = mapToItem(null, m.x, m.y); button.rightClicked() } else button.clicked() }
        onDoubleClicked: m => { if (m.button === Qt.LeftButton) button.doubleClicked() }
    }
}
