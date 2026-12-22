import QtQuick
import QtQuick.Controls

TextField {
    id: field
    color: Theme.fg
    placeholderTextColor: "#8b949e"
    selectByMouse: true
    font { family: "Segoe UI"; pixelSize: 13 }
    implicitHeight: 30
    background: Rectangle { color: Theme.bg; radius: 5; border.color: field.activeFocus ? Theme.accent : Theme.line }
}
