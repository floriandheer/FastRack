import QtQuick
import QtQuick.Window

// A tool in a window of its own, for the other screen. Closing it leaves its job running in the bar of the hub.
Window {
    id: own
    required property var hub
    required property var frame
    property bool done: false
    signal left()
    objectName: "toolWindow"
    transientParent: null
    title: frame.title + (frame.about ? " \u00b7 " + frame.about : "")
    flags: Qt.Window | Theme.inFront | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
    width: 900; height: 640
    minimumWidth: 620; minimumHeight: 420
    color: Theme.bg
    visible: true
    function leave() {              // its frame closes, or goes back into the hub
        if (done) return
        done = true
        if (active) hub.takeKeys()
        own.left()
        own.destroy()
    }
    onClosing: if (!done) frame.close()
    Component.onCompleted: { requestActivate(); page.start() }
    Connections { target: own ? own.frame : null
        function onClosed() { own.leave() }
        function onFront() { own.show(); own.raise(); own.requestActivate() }
        function onChanged() { if (own && !own.frame.popped) own.leave() } }
    Shortcut { sequence: "Ctrl+D"; onActivated: own.frame.popOut() }
    Shortcut { sequences: Theme.mac ? ["F5", "Ctrl+R"] : ["F5"]; onActivated: own.frame.reread() }
    Shortcut { sequence: "F1"; onActivated: own.hub.openHelp() }
    ToolFrame { id: page; anchors.fill: parent; hub: own.hub; frame: own.frame; onPassed: event => event.accepted = false }
}
