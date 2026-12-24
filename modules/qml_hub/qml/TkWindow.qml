import QtQuick
import QtQuick.Window

// A Tk Toplevel: a window of its own, with Windows' title bar.
Window {
    id: win
    property var w
    property color fill
    property bool blocking: false       // Tk's grab_set: nothing else until it closes
    property bool fixed: false
    property bool above: false          // always on top
    property bool bare: false           // no frame
    property bool live: false           // it wants clicks beside its widgets
    property Item holder: inside
    readonly property bool isTk: true
    visible: false
    color: Theme.surface(fill)
    modality: blocking ? Qt.ApplicationModal : Qt.NonModal
    flags: bare ? Qt.Tool | Qt.FramelessWindowHint | (above ? Qt.WindowStaysOnTopHint : 0)
           : Qt.Window | Theme.inFront | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint
           | (above ? Qt.WindowStaysOnTopHint : 0) | (blocking ? 0 : Qt.WindowMinimizeButtonHint) | (fixed || blocking ? 0 : Qt.WindowMaximizeButtonHint)
    onClosing: event => { event.accepted = false; w.close() }       // Python decides, and destroys it
    onWidthChanged: if (visible) w.resized(width, height)
    onHeightChanged: if (visible) w.resized(width, height)
    onVisibleChanged: if (visible) { const f = activeFocusItem; if (!f || f.cursorPosition === undefined) { scope.forceActiveFocus(); w.opened() } }
    onActiveChanged: w.event_(active ? "<FocusIn>" : "<FocusOut>")
    FocusScope {
        id: scope
        anchors.fill: parent
        focus: true
        Keys.onPressed: event => {
            // Enter opened this window and is still down: it doesn't also say OK, or print.
            if (event.isAutoRepeat && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) event.accepted = true
            else if (event.key === Qt.Key_Escape) { if (!win.w.key("Escape")) win.w.close(); event.accepted = true }
            else event.accepted = win.w.pressed(event.key, event.modifiers)
        }
        Keys.onReleased: event => { win.w.released(event.key, event.isAutoRepeat); event.accepted = false }
        MouseArea { anchors.fill: parent; enabled: win.live; onClicked: mouse => win.w.event_("<Button-1>", mouse.x, mouse.y) }
        Item { id: inside; anchors.fill: parent }
    }
}
