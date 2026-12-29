import QtQuick

// A button. `focused` is the keyboard cursor inside a side panel (see NavPanel).
Rectangle {
    id: button
    property string icon
    property string text
    property string hint
    property bool on: false
    property bool enabledLook: true
    property bool focused: false
    property bool alignLeft: false
    property color base: Theme.button
    property color ink: Theme.on(base)
    property color iconInk: label.color
    property int size: 13
    property bool bold: false
    property bool italic: false
    property bool strikeout: false
    property bool navigable: true
    property bool animated: true
    signal clicked()
    signal rightClicked()
    signal hinted(string text)

    implicitWidth: label.implicitWidth + 24 + label.room
    implicitHeight: 30
    radius: 5
    opacity: enabledLook ? 1 : 0.45
    color: on ? Theme.primary : area.containsMouse || focused ? Theme.lit(base) : base
    border { width: focused ? 2 : 0; color: Theme.accent }
    Behavior on color { enabled: button.animated; ColorAnimation { duration: 90 } }

    Glyph { id: mark; anchors { right: label.left; rightMargin: button.text ? 6 : 0; verticalCenter: parent.verticalCenter } text: button.icon; color: button.iconInk; size: button.size }
    Text {
        id: label
        readonly property int room: button.icon ? mark.width + mark.anchors.rightMargin : 0
        anchors { verticalCenter: parent.verticalCenter; left: button.alignLeft ? parent.left : undefined; leftMargin: 12 + room
                  horizontalCenter: button.alignLeft ? undefined : parent.horizontalCenter; horizontalCenterOffset: room / 2 }
        width: Math.max(0, Math.min(implicitWidth, button.width - 12 - room))
        elide: Text.ElideRight
        textFormat: Text.PlainText
        text: button.text
        color: button.on && Theme.light ? Theme.on(Theme.primary) : button.ink
        font { pixelSize: button.size; bold: button.bold; italic: button.italic; strikeout: button.strikeout }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        enabled: button.enabledLook
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        onEntered: if (button.hint) button.hinted(button.hint)
        onExited: if (button.hint) button.hinted("")
        onClicked: mouse => mouse.button === Qt.RightButton ? button.rightClicked() : button.clicked()
    }
}
