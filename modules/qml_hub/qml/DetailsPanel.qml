import QtQuick

NavPanel {
    id: panel
    required property var hub
    readonly property var tracker: hub.tracker
    readonly property var p: tracker.details
    onPChanged: repair()
    readonly property real half: (panelWidth - 36 - 6) / 2

    Heading { text: "SELECTED PROJECT"; topPadding: 0 }
    Text { visible: !panel.p.pid; text: "No project selected"; color: Theme.muted; font.pixelSize: 13 }
    Column {
        visible: !!panel.p.pid
        width: parent.width
        spacing: 10
        Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.p.name || ""; color: Theme.fg; font { pixelSize: 18; bold: true } }
        Text { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.p.client || ""; color: Theme.muted; font.pixelSize: 13 }
        Row {
            spacing: 6
            FlatButton { width: panel.half; height: 34; base: Theme.green; text: "Open folder"; onClicked: panel.tracker.do("open") }
            FlatButton { width: panel.half; height: 34; text: "Deck"; hint: "A small window with this project's tools (Ctrl+D)"; onHinted: t => panel.hub.set_hint(t); onClicked: panel.tracker.do("deck") }
        }
        Row {
            spacing: 6
            FlatButton { width: panel.half; text: panel.p.starred ? "\u2605 Starred" : "\u2606 Star"; ink: panel.p.starred ? Theme.star : Theme.fg; onClicked: panel.tracker.star() }
            FlatButton { width: panel.half; text: "Record"; hint: "Everything about this project (Ctrl+I)"; onHinted: t => panel.hub.set_hint(t); onClicked: panel.tracker.do("record") }
        }
        Grid {
            columns: 2; columnSpacing: 12; rowSpacing: 3
            Repeater {
                model: { const out = []; for (const f of panel.p.facts || []) out.push(f.label, f.value); return out }
                Text { required property var modelData; required property int index
                       width: index % 2 ? panel.panelWidth - 120 : implicitWidth; wrapMode: Text.Wrap; textFormat: Text.PlainText
                       text: modelData; color: index % 2 ? Theme.fg : "#8b949e"; font.pixelSize: 13 }
            }
        }
        Steps { width: parent.width; project: panel.p; onTicked: (k, on) => panel.tracker.tick(k, on); onNextStep: panel.tracker.do("nextStep"); onHinted: t => panel.hub.set_hint(t) }

        Heading { visible: actions.count > 0 || !!panel.p.web; text: "ACTIONS" }
        Repeater {
            id: actions
            model: panel.p.actions || []
            FlatButton { required property var modelData; width: panel.panelWidth - 36; alignLeft: true
                         base: panel.p.nextStep ? Theme.button : Qt.darker(modelData.color, 1.5)
                         text: modelData.icon + "  " + modelData.name; onClicked: panel.tracker.runAction(panel.p.pid, modelData.key) }
        }
        FlatButton { visible: !!panel.p.web; width: parent.width; alignLeft: true; text: "\ud83c\udf10  " + (panel.p.website || "Set the website address")
                     hint: "Click: open the website  \u00b7  Right-click: change its address"; onHinted: t => panel.hub.set_hint(t)
                     onClicked: panel.tracker.do("website"); onRightClicked: panel.tracker.do("editWebsite") }

        Heading { text: "DOCUMENTS" }
        Row {
            spacing: 6
            FlatButton { width: panel.half; text: panel.p.hasDetails ? "Project details" : "Create details"; onClicked: panel.tracker.do("document") }
            FlatButton { width: panel.half; text: "Print"; onClicked: panel.tracker.do("print") }
        }
        Row {
            spacing: 6
            visible: !!panel.p.order || !!panel.p.canInvoice
            FlatButton { visible: !!panel.p.order; width: panel.half; text: "Order details"; onClicked: panel.tracker.do("order") }
            FlatButton { visible: !!panel.p.canInvoice; width: panel.half; text: "Invoice"; onClicked: panel.tracker.do("invoice") }
        }

        Heading { text: "FOLDER" }
        PathRow { visible: !!panel.p.active && panel.p.activePath !== panel.p.rawPath; label: "Active"; path: panel.p.activePath || ""; onClicked: panel.tracker.do("openActive"); onRightClicked: panel.tracker.do("copyActive"); onHinted: t => panel.hub.set_hint(t) }
        PathRow { label: panel.p.archived ? "Archive" : "On disk"; path: panel.p.rawPath || ""; onClicked: panel.tracker.do("openRaw"); onRightClicked: panel.tracker.do("copyRaw"); onHinted: t => panel.hub.set_hint(t) }

        Heading { text: "MANAGE" }
        Row {
            spacing: 6
            FlatButton { width: panel.half; text: "Rename\u2026"; onClicked: panel.tracker.do("rename") }
            FlatButton { visible: !!panel.p.active; width: panel.half; text: "Archive\u2026"; onClicked: panel.tracker.do("archive") }
            FlatButton { visible: !!panel.p.archived; width: panel.half; text: "Restore\u2026"; onClicked: panel.tracker.do("restore") }
        }
        Row {
            spacing: 6
            FlatButton { width: panel.half; text: "Log note\u2026"; hint: "Add a line to this category's notes"; onHinted: t => panel.hub.set_hint(t); onClicked: panel.tracker.do("log") }
            FlatButton { visible: !!panel.p.active && !!panel.p.sandbox; width: panel.half; text: "Promote\u2026"; hint: "Move this sandbox project to the active projects"; onHinted: t => panel.hub.set_hint(t); onClicked: panel.tracker.do("promote") }
        }
        Heading { visible: !!panel.p.notes; text: "NOTES" }
        Text { visible: !!panel.p.notes; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.p.notes || ""; color: Theme.muted; font.pixelSize: 13 }
    }
}
