import QtQuick
import QtQuick.Window

// "Pop out": a small always-on-top window with one project's green button, folder, record and tools.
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
    function press(command, other) { hub.tracker.doOf(project.pid, command, other) }
    function show() { const now = hub.tracker.deck(project.pid); if (now.pid) project = now; else deck.close() }
    onActiveChanged: if (active) hub.tracker.readDeck(project.pid)
    Component.onCompleted: hub.tracker.readDeck(project.pid)
    Connections { target: deck.hub.tracker; function onDeckChanged(pid) { if (pid === deck.project.pid) deck.show() } }
    Connections { target: deck.hub.jobs; function onChanged() { deck.show() } }
    onClosing: { if (active) hub.takeKeys(); deck.destroy() }
    Item { focus: true; Keys.onEscapePressed: deck.close() }
    Column {
        id: column
        x: 14; y: 14; width: 232
        spacing: 7
        Row {
            spacing: 6
            Glyph { id: mark; text: deck.project.icon || ""; size: 15 }
            Text { width: column.width - mark.width - 6; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: deck.project.name; color: Theme.fg; font { pixelSize: 18; bold: true } }
        }
        Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: [deck.project.client, deck.project.date].filter(x => x).join(" \u00b7 "); color: Theme.muted; font.pixelSize: 12 }
        PanelButtons { width: parent.width; p: deck.project; more: false; onPressed: (command, other) => deck.press(command, other) }
        FlatButton { visible: !(deck.project.usual || []).some(r => r.command === "record"); width: parent.width; text: "Full record"; onClicked: deck.press("record", false) }
        Repeater {
            model: deck.project.more || []
            FlatButton { required property var modelData; width: 232; alignLeft: true; icon: modelData.icon; text: modelData.text
                         onClicked: deck.press(modelData.command, false); onRightClicked: if (modelData.other) deck.press(modelData.command, true) }
        }
    }
}
