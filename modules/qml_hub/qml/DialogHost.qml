import QtQuick
import QtQuick.Controls

// The questions Python asks (runtime.Dialogs).
Popup {
    id: host
    required property var dialogs
    readonly property var q: dialogs.current
    signal answered()
    anchors.centerIn: Overlay.overlay
    modal: true
    z: 10
    closePolicy: Popup.NoAutoClose
    visible: q.kind !== undefined
    width: Math.min(560, parent ? parent.width - 60 : 560)
    padding: 22
    background: Rectangle { color: Theme.card; radius: 8; border.color: ({error: Theme.error, warning: Theme.warning})[host.q.level] || Theme.line }
    Overlay.modal: Rectangle { color: "#a0000000" }
    onQChanged: if (q.kind !== undefined) { choice = 0; entry.text = q.initial; Qt.callLater(focusIt) }
    onOpened: focusIt()
    property int choice: 0
    function focusIt() { if (q.kind === "text") { entry.forceActiveFocus(); entry.selectAll() } else body.forceActiveFocus() }
    function reply(i) { const text = entry.text; answered(); dialogs.answer(i, text) }

    contentItem: Column {
        id: body
        spacing: 14
        focus: true
        Keys.onEscapePressed: host.reply(-1)
        Keys.onReturnPressed: host.reply(host.choice)
        Keys.onEnterPressed: host.reply(host.choice)
        Keys.onLeftPressed: host.choice = Math.max(0, host.choice - 1)
        Keys.onRightPressed: host.choice = Math.min((host.q.buttons || []).length - 1, host.choice + 1)
        Keys.onTabPressed: host.choice = (host.choice + 1) % Math.max(1, (host.q.buttons || []).length)
        Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: host.q.title || ""; color: Theme.fg; font { pixelSize: 17; bold: true } }
        ScrollView {
            width: parent.width
            height: Math.min(message.implicitHeight, 380)
            contentWidth: availableWidth
            Text { id: message; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: host.q.message || ""; color: Theme.muted; font.pixelSize: 14 }
        }
        Field { id: entry; visible: host.q.kind === "text"; width: parent.width; onAccepted: host.reply(0); Keys.onEscapePressed: host.reply(-1) }
        Row {
            anchors.right: parent.right
            spacing: 8
            Repeater {
                model: host.q.buttons || []
                FlatButton { required property string modelData; required property int index; text: modelData; focused: host.choice === index
                             base: index === 0 ? "#1f6feb" : Theme.button; onClicked: host.reply(index) }
            }
        }
    }
}
