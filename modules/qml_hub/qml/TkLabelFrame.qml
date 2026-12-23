import QtQuick

Item {
    id: item
    property var w
    property color fill
    property int ring: 0
    property color ringColor
    property bool hand: false
    property string text
    property color ink
    property string family
    property int size: 13
    property bool bold: false
    property bool italic: false
    Rectangle { anchors { fill: parent; topMargin: item.size / 2 + 2 } color: Theme.surface(item.fill); radius: 6; border.color: Theme.line }
    Rectangle {
        x: 10; width: title.implicitWidth + 10; height: title.implicitHeight; color: Theme.surface(item.fill); visible: item.text !== ""
        Text { id: title; x: 5; text: item.text; color: Theme.over(item.fill, item.ink); textFormat: Text.PlainText; font { family: item.family; pixelSize: item.size; bold: item.bold } }
    }
}
