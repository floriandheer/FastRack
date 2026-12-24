import QtQuick
import QtQuick.Window

// "Pop out": a small always-on-top window with one project's folder, record and tools.
Window {
    id: deck
    required property var hub
    required property var project
    width: 260; height: column.height + 28
    // Named one by one: with "on top" added, Qt leaves out the title bar unless it is asked for.
    flags: Qt.Window | Theme.inFront | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowMinimizeButtonHint | Qt.WindowCloseButtonHint | Qt.WindowStaysOnTopHint
    minimumWidth: 260; maximumWidth: 260; minimumHeight: column.height + 28; maximumHeight: column.height + 28
    title: project.name || "Project"
    color: Theme.bg
    visible: true
    onClosing: { if (active) hub.takeKeys(); deck.destroy() }
    Item { focus: true; Keys.onEscapePressed: deck.close() }
    Column {
        id: column
        x: 14; y: 14; width: 232
        spacing: 7
        Row {
            spacing: 6
            Glyph { id: mark; text: deck.project.icon || ""; size: 15 }
            Text { width: column.width - mark.width - 6; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: deck.project.name; color: Theme.fg; font { pixelSize: 15; bold: true } }
        }
        Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: [deck.project.client, deck.project.date].filter(x => x).join(" \u00b7 "); color: Theme.muted; font.pixelSize: 12 }
        FlatButton { width: parent.width; height: 34; base: Theme.green; text: "Open folder"; onClicked: deck.hub.tracker.openFolderOf(deck.project.pid) }
        FlatButton { width: parent.width; text: "Full record"; onClicked: deck.hub.tracker.openRecord(deck.project.pid) }
        Text { visible: (deck.project.actions || []).length === 0; text: "No actions available"; color: Theme.muted; font.pixelSize: 12 }
        Repeater {
            model: deck.project.actions || []
            FlatButton { required property var modelData; width: 232; alignLeft: true; base: Theme.soft(modelData.color); icon: modelData.icon; text: modelData.name
                         onClicked: deck.hub.tracker.runAction(deck.project.pid, modelData.key); onRightClicked: deck.hub.tracker.openAction(deck.project.pid, modelData.key) }
        }
    }
}
