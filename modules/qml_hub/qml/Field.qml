import QtQuick
import QtQuick.Controls

TextField {
    id: field
    color: Theme.fg
    placeholderTextColor: Theme.dim
    selectByMouse: true
    font.pixelSize: 13
    implicitHeight: 30
    background: Rectangle { color: Theme.field; radius: 5; border.color: field.activeFocus ? Theme.accent : Theme.line }
}
