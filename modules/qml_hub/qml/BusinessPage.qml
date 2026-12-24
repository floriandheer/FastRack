import QtQuick

// The Business sections, drawn into `area` by tkqt.py: in the hub, or in a window of their own.
Item {
    id: page
    required property var hub
    property bool alone             // this is the page of BusinessWindow.qml
    readonly property var business: hub.business
    readonly property bool here: alone === business.apart       // else they are in the other one
    onHereChanged: take()
    signal touched()
    signal leaving()
    property Item fallback          // the hub's own keys, for what a widget here doesn't use
    readonly property bool typing: !!Window.activeFocusItem && Window.activeFocusItem.cursorPosition !== undefined
    Keys.forwardTo: typing || !fallback ? [] : [fallback]
    Keys.onEscapePressed: leaving()
    function move(dx, dy) { if (!here) return; if (dx) business.step(dx); else business.focusList() }
    function activate() { if (here) business.focusList(); else business.front() }
    function refresh() { business.reload() }
    function search() { business.front(); business.focusSearch() }
    Row {
        id: heading
        visible: !page.alone        // the window has a title bar
        x: 20; y: 12; height: 30; spacing: 14
        Text { anchors.verticalCenter: parent.verticalCenter; text: "Business"; color: Theme.fg; font { pixelSize: 22; bold: true } }
        Places { hub: page.hub }
    }
    Item {
        id: area
        anchors { fill: parent; topMargin: page.alone ? 0 : 52 }
        clip: true
        onWidthChanged: Qt.callLater(page.fit)
        onHeightChanged: Qt.callLater(page.fit)
    }
    Column {
        objectName: "businessElsewhere"
        visible: !page.here
        anchors.centerIn: area
        spacing: 14
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Business is in its own window"; color: Theme.muted; font.pixelSize: 15 }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 8
            FlatButton { text: "Show it"; onClicked: page.business.front() }
            FlatButton { text: "Put it back here"; onClicked: page.business.popOut() }
        }
    }
    function fit() { if (here && area.width > 50 && area.height > 50) business.resize(area.width, area.height) }
    function take() { if (here) { business.show(area); fit() } }
    Component.onCompleted: take()
    Component.onDestruction: if (here) business.hide()
    TapHandler { onPressedChanged: if (pressed) page.touched() }
}
