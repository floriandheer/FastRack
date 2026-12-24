import QtQuick
import QtQuick.Controls

Rectangle {
    id: item
    property var w
    property string value
    property color ink
    property color fill
    property bool off: false
    property bool wrap: true
    property string family
    property int size: 13
    property bool bold: false
    property bool italic: false
    color: Theme.light ? Theme.field : fill
    radius: 5
    border.color: area.activeFocus ? Theme.accent : Theme.line
    activeFocusOnTab: false
    onActiveFocusChanged: if (activeFocus) area.forceActiveFocus()
    readonly property var document: area.textDocument
    // What was added at the end is added at the end: a log keeps its place and stays quick.
    onValueChanged: {
        const old = area.text
        if (old === value) return
        if (old && value.startsWith(old)) area.insert(area.length, value.slice(old.length))
        else area.text = value
    }
    function reveal(at) {
        const flick = scroll.contentItem, line = area.positionToRectangle(at)
        if (at >= area.length) flick.contentY = Math.max(0, area.implicitHeight - flick.height)
        else if (line.y < flick.contentY || line.y + line.height > flick.contentY + flick.height) flick.contentY = Math.max(0, line.y - 8)
    }
    function shade(c) { return Theme.ink(c) }
    Connections { target: Theme; function onLightChanged() { item.w.relit() } }
    ScrollView {
        id: scroll
        anchors { fill: parent; margins: 1 }
        TextArea {
            id: area
            readOnly: item.off
            color: Theme.ink(item.ink)
            selectByMouse: true
            activeFocusOnTab: true
            wrapMode: item.wrap ? TextArea.Wrap : TextArea.NoWrap
            textFormat: TextEdit.PlainText
            font { family: item.family; pixelSize: item.size; bold: item.bold }
            background: null
            KeyNavigation.priority: KeyNavigation.BeforeItem
            Keys.onTabPressed: nextItemInFocusChain().forceActiveFocus()
            Keys.onBacktabPressed: nextItemInFocusChain(false).forceActiveFocus()
            onTextChanged: if (activeFocus && text !== item.value) { item.value = text; item.w.typed(text) }
        }
    }
}
