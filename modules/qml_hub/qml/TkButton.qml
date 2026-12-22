import QtQuick

Item {
    id: item
    property var w
    property string text
    property color ink
    property color fill
    property bool off: false
    property string family
    property int size: 13
    property bool bold: false
    property bool italic: false
    activeFocusOnTab: !off
    Keys.onSpacePressed: w.click()
    Keys.onReturnPressed: w.click()
    Keys.onEnterPressed: w.click()
    HoverHandler { onHoveredChanged: item.w.event_(hovered ? "<Enter>" : "<Leave>") }
    FlatButton { anchors.fill: parent; text: item.text; animated: false
                 base: Qt.colorEqual(item.fill, Theme.bg) || Qt.colorEqual(item.fill, Theme.raised) ? Theme.button : item.fill; ink: item.ink; size: item.size; bold: item.bold
                 enabledLook: !item.off; focused: item.activeFocus; onClicked: item.w.click() }
}
