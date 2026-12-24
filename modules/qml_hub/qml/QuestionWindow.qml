import QtQuick
import QtQuick.Window

// A question asked by a window other than the hub's own: over that window, with a title bar.
Window {
    id: win
    required property var dialogs
    objectName: "questionWindow"
    transientParent: dialogs.over && dialogs.over.visible ? dialogs.over : null     // alone when a tool asks before it has a window
    visible: dialogs.over !== null && question.q.kind !== undefined
    modality: Qt.ApplicationModal
    flags: Qt.Dialog | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint
    title: question.q.title || "FastRack"
    color: Theme.card
    readonly property int tall: Math.max(110, Math.ceil(question.implicitHeight) + 44)
    width: 480; height: tall
    minimumWidth: 480; maximumWidth: 480; minimumHeight: tall; maximumHeight: tall
    onClosing: event => { event.accepted = false; question.reply(-1) }
    onVisibleChanged: if (visible) {
        const over = dialogs.over
        x = over.x + (over.width - width) / 2; y = over.y + Math.max(40, (over.height - height) / 2)
        requestActivate(); question.start()
    }
    Question { id: question; x: 22; y: 22; width: parent.width - 44; dialogs: win.dialogs; heading: false }
}
