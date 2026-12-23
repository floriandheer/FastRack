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
    onValueChanged: if (area.text !== value) area.text = value
    ScrollView {
        anchors { fill: parent; margins: 1 }
        TextArea {
            id: area
            text: item.value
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
            onTextChanged: if (activeFocus && text !== item.value) item.w.typed(text)
        }
    }
}
