import QtQuick

// A button. `focused` is the keyboard cursor inside a side panel (see NavPanel).
Rectangle {
    id: button
    property string text
    property string hint
    property bool on: false
    property bool enabledLook: true
    property bool focused: false
    property bool alignLeft: false
    property color base: Theme.button
    property color ink: Theme.on(base)
    property int size: 13
    property bool bold: false
    property bool navigable: true
    property bool animated: true
    signal clicked()
    signal rightClicked()
    signal hinted(string text)

    implicitWidth: label.implicitWidth + 24
    implicitHeight: 30
    radius: 5
    opacity: enabledLook ? 1 : 0.45
    color: on ? Theme.primary : area.containsMouse || focused ? Theme.lit(base) : base
    border { width: focused ? 2 : 0; color: Theme.accent }
    Behavior on color { enabled: button.animated; ColorAnimation { duration: 90 } }

    Text {
        id: label
        anchors { verticalCenter: parent.verticalCenter; left: button.alignLeft ? parent.left : undefined; leftMargin: 12
                  horizontalCenter: button.alignLeft ? undefined : parent.horizontalCenter }
        width: Math.min(implicitWidth, button.width - 12)
        elide: Text.ElideRight
        textFormat: Text.PlainText
        text: button.text
        color: button.on && Theme.light ? Theme.on(Theme.primary) : button.ink
        font { family: "Segoe UI"; pixelSize: button.size; bold: button.bold }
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
