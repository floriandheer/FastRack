import QtQuick
import QtQuick.Controls

// The question Python asks (runtime.Dialogs): its text, entry and buttons.
Column {
    id: body
    required property var dialogs
    readonly property var q: dialogs.current
    property bool heading: true
    property int choice: 0
    signal answered()
    function start() {
        if (q.kind === undefined || !visible) return
        choice = 0; entry.text = q.initial
        if (q.kind === "text") { entry.forceActiveFocus(); entry.selectAll() } else body.forceActiveFocus()
    }
    function reply(i) { const text = entry.text; answered(); dialogs.answer(i, text) }
    onQChanged: Qt.callLater(start)
    spacing: 14
    focus: true
    Keys.onEscapePressed: body.reply(-1)
    Keys.onReturnPressed: body.reply(body.choice)
    Keys.onEnterPressed: body.reply(body.choice)
    Keys.onLeftPressed: body.choice = Math.max(0, body.choice - 1)
    Keys.onRightPressed: body.choice = Math.min((body.q.buttons || []).length - 1, body.choice + 1)
    Keys.onTabPressed: body.choice = (body.choice + 1) % Math.max(1, (body.q.buttons || []).length)
    Text { visible: body.heading; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: body.q.title || ""; color: Theme.fg; font { pixelSize: 17; bold: true } }
    ScrollView {
        width: parent.width
        height: Math.min(message.implicitHeight, 380)
        contentWidth: availableWidth
        Text { id: message; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: Theme.keys(body.q.message || ""); color: Theme.muted; font.pixelSize: 14 }
    }
    Field { id: entry; visible: body.q.kind === "text"; width: parent.width; onAccepted: body.reply(0); Keys.onEscapePressed: body.reply(-1) }
    Row {
        anchors.right: parent.right
        spacing: 8
        Repeater {
            model: body.q.buttons || []
            FlatButton { required property string modelData; required property int index; text: modelData; focused: body.choice === index
                         base: index === 0 ? Theme.primary : Theme.button; onClicked: body.reply(index) }
        }
    }
}
