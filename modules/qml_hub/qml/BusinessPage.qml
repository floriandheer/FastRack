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
    Item { id: area; anchors.fill: parent; clip: true }
    onWidthChanged: Qt.callLater(fit)
    onHeightChanged: Qt.callLater(fit)
    function fit() { if (width > 50 && height > 50) business.resize(width, height) }
    Component.onCompleted: { business.show(area); fit() }
    Component.onDestruction: business.hide()
    TapHandler { onPressedChanged: if (pressed) page.touched() }
}
