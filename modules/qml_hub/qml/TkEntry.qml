import QtQuick
import QtQuick.Controls

Field {
    id: item
    property var w
    property string value
    property bool off: false
    property bool locked: false
    property bool secret: false
    property bool mono: false
    enabled: !off
    opacity: off ? 0.55 : 1
    readOnly: locked
    echoMode: secret ? TextInput.Password : TextInput.Normal
    font.family: mono ? "Consolas" : "Segoe UI"
    onValueChanged: if (text !== value) text = value
    onTextEdited: w.typed(text)
    onActiveFocusChanged: w.event_(activeFocus ? "<FocusIn>" : "<FocusOut>")
    Keys.onPressed: event => event.accepted = keyed(event)
    function keyed(event) {
        const name = ({[Qt.Key_Return]: "Return", [Qt.Key_Enter]: "Return", [Qt.Key_Escape]: "Escape", [Qt.Key_Up]: "Up", [Qt.Key_Down]: "Down"})[event.key]
        return name ? w.key(name) : false
    }
}
