import QtQuick
import QtQuick.Window

// A Tk Toplevel: a window of its own, with Windows' title bar.
Window {
    id: win
    property var w
    property color fill
    property bool blocking: false       // Tk's grab_set: nothing else until it closes
    property bool fixed: false
    property Item holder: inside
    readonly property bool isTk: true
    visible: false
    color: Theme.surface(fill)
    modality: blocking ? Qt.ApplicationModal : Qt.NonModal
    flags: Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint
           | (blocking ? 0 : Qt.WindowMinimizeButtonHint) | (fixed || blocking ? 0 : Qt.WindowMaximizeButtonHint)
    onClosing: event => { event.accepted = false; w.close() }       // Python decides, and destroys it
    onWidthChanged: if (visible) w.resized(width, height)
    onHeightChanged: if (visible) w.resized(width, height)
    onVisibleChanged: if (visible) { const f = activeFocusItem; if (!f || f.cursorPosition === undefined) { scope.forceActiveFocus(); w.opened() } }
    FocusScope {
        id: scope
        anchors.fill: parent
        focus: true
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Escape) { if (!win.w.key("Escape")) win.w.close(); event.accepted = true }
            else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) event.accepted = win.w.key("Return")
            else if (event.key === Qt.Key_F5) event.accepted = win.w.key("F5")
        }
        Item { id: inside; anchors.fill: parent }
    }
}
