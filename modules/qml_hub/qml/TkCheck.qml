import QtQuick

Item {
    id: item
    property var w
    property string text
    property color ink
    property bool checked: false
    property bool off: false
    property bool round: false
    activeFocusOnTab: !off
    onActiveFocusChanged: if (activeFocus) box.forceActiveFocus()
    Check { id: box; anchors.verticalCenter: parent.verticalCenter; activeFocusOnTab: false; text: item.text; on: item.checked
            locked: item.off; circle: item.round; onToggled: item.w.click() }
}
