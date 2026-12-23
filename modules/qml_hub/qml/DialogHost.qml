import QtQuick
import QtQuick.Controls

// The questions Python asks (runtime.Dialogs).
Popup {
    id: host
    required property var dialogs
    readonly property var q: dialogs.current
    signal answered()
    anchors.centerIn: Overlay.overlay
    modal: true
    z: 10
    closePolicy: Popup.NoAutoClose
    visible: q.kind !== undefined && dialogs.over === null
    width: Math.min(560, parent ? parent.width - 60 : 560)
    padding: 22
    background: Rectangle { color: Theme.card; radius: 8; border.color: ({error: Theme.error, warning: Theme.warning})[host.q.level] || Theme.line }
    Overlay.modal: Rectangle { color: Theme.shade }
    onOpened: question.start()

    contentItem: Question { id: question; dialogs: host.dialogs; onAnswered: host.answered() }
}
