import QtQuick

Item {
    id: item
    property var w
    property color fill
    property int ring: 0
    property color ringColor
    property bool hand: false
    property var titles: []
    property int current: 0
    clip: true
    Rectangle { width: parent.width; height: 1; y: 35; color: Theme.line }
    Row {
        spacing: 2
        Repeater {
            model: item.titles
            Item {
                id: tab
                required property string modelData
                required property int index
                readonly property bool on: index === item.current
                width: label.implicitWidth + 26; height: 35
                activeFocusOnTab: on
                Keys.onLeftPressed: item.go(-1)
                Keys.onRightPressed: item.go(1)
                Rectangle { anchors { fill: parent; margins: 2 } radius: 5; color: tab.activeFocus ? Theme.picked : area.containsMouse ? Theme.hover : "transparent" }
                Text { id: label; anchors.centerIn: parent; text: tab.modelData; color: tab.on ? Theme.fg : Theme.muted; font { family: "Segoe UI"; pixelSize: 13; bold: tab.on } }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; color: Theme.accent; visible: tab.on }
                MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: item.w.tab(tab.index) }
            }
        }
        id: tabs
    }
    function go(d) {
        const i = Math.max(0, Math.min(titles.length - 1, current + d))
        w.tab(i)
        tabs.children[i].forceActiveFocus()
    }
}
