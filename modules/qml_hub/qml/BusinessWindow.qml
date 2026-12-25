import QtQuick
import QtQuick.Window

// Business in a window of its own, beside the hub. Closing it puts Business back in the hub, as it was.
Window {
    id: own
    required property var hub
    readonly property bool isPage: true         // what is opened from here belongs to this window (tkqt.py)
    objectName: "businessWindow"
    transientParent: null                       // it has its own button on the taskbar, and the hub can be in front of it
    title: "Business"
    flags: Qt.Window | Theme.inFront | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
    minimumWidth: 1000; minimumHeight: 500
    color: Theme.bg
    Component.onCompleted: hub.business.opened(own)
    onClosing: { if (active) hub.takeKeys(); hub.business.closed() }

    component Hot: Shortcut { enabled: !own.hub.dialogs.current.kind }
    Hot { sequence: "F1"; onActivated: own.hub.openHelp() }
    Hot { sequences: Theme.mac ? ["F5", "Ctrl+R"] : ["F5"]; onActivated: page.refresh() }
    Hot { sequence: "Ctrl+F"; onActivated: page.search() }
    Hot { sequence: "Ctrl+D"; onActivated: own.hub.business.popOut() }
    Item {
        id: keys
        anchors.fill: parent
        focus: true
        Keys.onPressed: event => {              // as in the hub
            event.accepted = true
            if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier)) event.accepted = false
            else if (event.key === Qt.Key_Left) page.move(-1, 0)
            else if (event.key === Qt.Key_Right) page.move(1, 0)
            else if (event.key === Qt.Key_Down || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) page.activate()
            else if (event.key === Qt.Key_Slash) page.search()
            else if (event.key === Qt.Key_R && page.side) { if (!event.isAutoRepeat) page.business.do("green") }
            else event.accepted = false
        }
    }
    PlacesBox { x: 16; y: 16; title: "BUSINESS"; rows: own.hub.business.places; active: own.hub.business.active
                onPicked: index => own.hub.business.open(rows[index].key) }
    BusinessPage { id: page; anchors { fill: parent; leftMargin: 300 } hub: own.hub; alone: true; fallback: keys; onLeaving: keys.forceActiveFocus() }
}
