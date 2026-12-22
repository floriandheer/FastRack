import QtQuick

// The Overview's Selected Project panel.
NavPanel {
    id: panel
    required property var hub
    readonly property var board: hub.overview
    readonly property var p: board.details
    onPChanged: repair()
    readonly property real half: (panelWidth - 36 - 6) / 2
    Heading { text: "SELECTED PROJECT"; topPadding: 0 }
    Text { visible: !panel.p.pid; text: "No project selected"; color: Theme.muted; font.pixelSize: 13 }
    Column {
        visible: !!panel.p.pid
        width: parent.width
        spacing: 10
        Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.p.name || ""; color: Theme.fg; font { pixelSize: 18; bold: true } }
        Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: Theme.muted; font.pixelSize: 13
               text: [panel.p.client, panel.p.category, panel.p.date].filter(x => x).join(" \u00b7 ") }
        Steps { width: parent.width; project: panel.p; onTicked: (k, on) => panel.board.tick(k, on); onNextStep: panel.board.do("nextStep"); onHinted: t => panel.hub.set_hint(t) }
        FlatButton { visible: !!panel.p.ready; width: parent.width; height: 34; base: Theme.green; text: "Archive"; onClicked: panel.board.do("archive") }
        Row {
            spacing: 6
            FlatButton { width: panel.half; text: "Open folder"; onClicked: panel.board.do("open") }
            FlatButton { width: panel.half; text: "Deck"; onClicked: panel.board.do("deck") }
        }
        Row {
            spacing: 6
            FlatButton { width: panel.half; text: panel.p.starred ? "\u2605 Starred" : "\u2606 Star"; ink: panel.p.starred ? Theme.star : Theme.fg; onClicked: panel.board.do("star") }
            FlatButton { width: panel.half; text: "Record"; onClicked: panel.board.do("record") }
        }
        FlatButton { width: parent.width; text: "Show in its category"; onClicked: panel.hub.showProject(panel.p.pid) }
        Heading { text: "FOLDER" }
        PathRow { label: ""; path: panel.p.folder || ""; onClicked: panel.board.do("open"); onRightClicked: { panel.hub.copy(path) } onHinted: t => panel.hub.set_hint(t) }
        Heading { visible: !!panel.p.notes; text: "NOTES" }
        Text { visible: !!panel.p.notes; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.p.notes || ""; color: Theme.muted; font.pixelSize: 13 }
    }
}
