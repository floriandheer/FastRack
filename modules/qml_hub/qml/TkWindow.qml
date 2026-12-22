import QtQuick
import QtQuick.Controls

// A Tk Toplevel: a popup over the hub.
Popup {
    id: popup
    property var w
    property string title
    property color fill
    property int innerWidth: 400
    property int innerHeight: 200
    property Item holder: inside
    property bool tip: false
    property int tipX: 0
    property int tipY: 0
    anchors.centerIn: tip ? undefined : Overlay.overlay
    x: tipX
    y: tipY
    modal: !tip
    focus: !tip
    closePolicy: Popup.NoAutoClose
    padding: 1
    Overlay.modal: Rectangle { color: "#a0000000" }
    background: Rectangle { color: popup.fill; radius: 8; border.color: Theme.line }
    onOpened: if (!tip) { const f = scope.Window.activeFocusItem; if (!f || f.cursorPosition === undefined || !within(f)) { scope.forceActiveFocus(); w.opened() } }
    function within(f) { while (f && f !== inside) f = f.parent; return !!f }
    contentItem: FocusScope {
        id: scope
        focus: true
        implicitWidth: popup.innerWidth
        implicitHeight: popup.innerHeight + (popup.tip ? 0 : 40)
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Escape) { if (!popup.w.key("Escape")) popup.w.close(); event.accepted = true }
            else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) event.accepted = popup.w.key("Return")
            else if (event.key === Qt.Key_F5) event.accepted = popup.w.key("F5")
            else event.accepted = !(event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab)      // not to the hub's shortcuts
        }
        Text { visible: !popup.tip; x: 16; height: 40; verticalAlignment: Text.AlignVCenter; text: popup.title; color: Theme.fg; font { family: "Segoe UI"; pixelSize: 15; bold: true } }
        FlatButton { visible: !popup.tip; anchors { right: parent.right; rightMargin: 6 } y: 6; width: 30; height: 28; base: "transparent"; text: "\u2715"; onClicked: popup.w.close() }
        Rectangle { visible: !popup.tip; y: 39; width: parent.width; height: 1; color: Theme.line }
        Item { id: inside; y: popup.tip ? 0 : 40; width: popup.innerWidth; height: popup.innerHeight }
    }
}
