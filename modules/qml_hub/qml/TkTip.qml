import QtQuick
import QtQuick.Controls

// A Toplevel without a frame: a tooltip in the window it belongs to.
Popup {
    id: popup
    property var w
    property color fill
    property int innerWidth: 100
    property int innerHeight: 20
    property Item holder: inside
    margins: 4
    padding: 1
    focus: false
    closePolicy: Popup.NoAutoClose
    background: Rectangle { color: Theme.surface(popup.fill); radius: 4; border.color: Theme.line }
    contentItem: Item { implicitWidth: popup.innerWidth; implicitHeight: popup.innerHeight; Item { id: inside; anchors.fill: parent } }
}
