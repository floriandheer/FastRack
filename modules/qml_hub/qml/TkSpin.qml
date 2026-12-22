import QtQuick

TkEntry {
    id: item
    rightPadding: 24
    Keys.onUpPressed: w.step(1)
    Keys.onDownPressed: w.step(-1)
    Column {
        anchors { right: parent.right; rightMargin: 2; verticalCenter: parent.verticalCenter }
        Repeater {
            model: [1, -1]
            Text {
                required property int modelData
                width: 20; height: 13; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                text: modelData > 0 ? "\u25b4" : "\u25be"; color: Theme.muted; font.pixelSize: 11
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: item.w.step(parent.modelData) }
            }
        }
    }
}
