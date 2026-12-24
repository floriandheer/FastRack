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
    FlatButton { anchors.fill: parent; text: Theme.keys(item.text); animated: false
                 base: Qt.colorEqual(item.fill, "#0d1117") || Qt.colorEqual(item.fill, "#161b22") ? Theme.button : Theme.surface(item.fill)
                 ink: Theme.over(item.fill, item.ink); size: item.size; bold: item.bold
                 enabledLook: !item.off; focused: item.activeFocus; onClicked: item.w.click() }
}
