import QtQuick

// The Business sections, drawn into `area` by tkqt.py.
Item {
    id: page
    required property var hub
    readonly property var business: hub.business
    signal touched()
    signal leaving()
    property Item fallback          // the hub's own keys, for what a widget here doesn't use
    readonly property bool typing: !!Window.activeFocusItem && Window.activeFocusItem.cursorPosition !== undefined
    Keys.forwardTo: typing || !fallback ? [] : [fallback]
    Keys.onEscapePressed: leaving()
    function move(dx, dy) { if (dx) business.step(dx); else business.focusList() }
    function activate() { business.focusList() }
    function refresh() { business.reload() }
    function search() { business.focusSearch() }
    Row {
        id: heading
        x: 20; y: 12; height: 30; spacing: 14
        Text { anchors.verticalCenter: parent.verticalCenter; text: "Business"; color: Theme.fg; font { family: "Segoe UI"; pixelSize: 22; bold: true } }
        Places { hub: page.hub }
    }
    Item {
        id: area
        anchors { fill: parent; topMargin: 52 }
        clip: true
        onWidthChanged: Qt.callLater(page.fit)
        onHeightChanged: Qt.callLater(page.fit)
    }
    function fit() { if (area.width > 50 && area.height > 50) business.resize(area.width, area.height) }
    Component.onCompleted: { business.show(area); fit() }
    Component.onDestruction: business.hide()
    TapHandler { onPressedChanged: if (pressed) page.touched() }
}
