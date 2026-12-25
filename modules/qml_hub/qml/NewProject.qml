import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: page
    required property var hub
    readonly property var form: hub.creation
    readonly property var v: form.values
    signal closed()
    color: Theme.bg
    Keys.onEscapePressed: { form.cancel(); closed() }
    Keys.onPressed: e => {
        if (e.key === Qt.Key_Return && (e.modifiers & Qt.ControlModifier)) { form.create(); e.accepted = true }
        else if (e.key >= Qt.Key_1 && e.key <= Qt.Key_9 && (e.modifiers & Qt.ControlModifier)) {
            const s = form.subtypes[e.key - Qt.Key_1]
            if (s) { form.choose(s.key); e.accepted = true }
        }
    }
    function begin() {
        if (!form.ready) page.forceActiveFocus()
        else (client.enabled ? client : project).forceActiveFocus()
    }
    Connections { target: page.form; function onChanged() { if (page.form.active) Qt.callLater(page.begin) } }

    component Label: Text { color: Theme.muted; font.pixelSize: 12 }

    Rectangle {
        id: bar
        width: parent.width; height: 48
        color: page.form.color
        FlatButton { x: 10; anchors.verticalCenter: parent.verticalCenter; text: "\u2039 Back"; base: "transparent"; ink: Theme.onColor; onClicked: { page.form.cancel(); page.closed() } }
        Text { anchors.centerIn: parent; text: page.form.title; color: Theme.onColor; font { pixelSize: 18; bold: true } }
    }
    ColumnLayout {
        visible: page.form.ready
        anchors { top: bar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom; margins: 20 }
        spacing: 14
        Segments {              // the kinds of this category, the one made last chosen
            objectName: "kinds"
            visible: page.form.subtypes.length > 1
            options: page.form.subtypes.map((s, i) => [s.key, s.name, "Ctrl+" + (i + 1) + "  \u00b7  What you typed stays"])
            value: page.form.subtype
            onPicked: key => page.form.choose(key)
            onHinted: t => page.hub.set_hint(t)
        }
        RowLayout {
            spacing: 14
            ColumnLayout {
                spacing: 3
                Label { text: "Client" }
                Field {
                    id: client
                    Layout.fillWidth: true
                    enabled: !page.v.personal
                    text: page.v.client || ""
                    onTextEdited: { page.form.set("client", text); suggestions.names = page.form.clients(text) }
                    onActiveFocusChanged: if (!activeFocus) Qt.callLater(() => suggestions.names = [])
                    Keys.onTabPressed: e => { if (suggestions.names.length) { suggestions.pick(suggestions.names[0]) } e.accepted = false }
                    Popup {
                        id: suggestions
                        property var names: []
                        function pick(name) { page.form.set("client", name); names = [] }
                        visible: names.length > 0 && client.activeFocus
                        y: client.height; width: client.width; padding: 1
                        closePolicy: Popup.NoAutoClose
                        background: Rectangle { color: Theme.card; border.color: Theme.line }
                        contentItem: Column {
                            Repeater {
                                model: suggestions.names
                                FlatButton { required property string modelData; width: client.width - 2; radius: 0; alignLeft: true; base: Theme.card; text: modelData; onClicked: suggestions.pick(modelData) }
                            }
                        }
                    }
                }
            }
            ColumnLayout {
                visible: page.form.kind !== "photo"; spacing: 3
                Label { text: "Project" }
                Field { id: project; Layout.fillWidth: true; text: page.v.project || ""; onTextEdited: page.form.set("project", text); onAccepted: page.form.create() }
            }
            ColumnLayout {
                visible: page.form.kind === "photo"; spacing: 3
                Label { text: "Location" }
                Field { id: location; Layout.fillWidth: true; text: page.v.location || ""; onTextEdited: page.form.set("location", text) }
            }
            ColumnLayout {
                visible: page.form.kind === "photo"; spacing: 3
                Label { text: "Activity / people" }
                Field { Layout.fillWidth: true; text: page.v.activity || ""; onTextEdited: page.form.set("activity", text); onAccepted: page.form.create() }
            }
            ColumnLayout {
                spacing: 3; Layout.maximumWidth: 120
                Label { text: "Date" }
                Field { Layout.preferredWidth: 120; text: page.v.date || ""; onTextEdited: page.form.set("date", text) }
            }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 16
            Check { visible: "personal" in page.v; text: "Personal"; on: !!page.v.personal; onToggled: on => page.form.set("personal", on) }
            Check { visible: "sandbox" in page.v; text: "Sandbox"; on: !!page.v.sandbox; onToggled: on => page.form.set("sandbox", on) }
            Check { visible: page.form.kind === "physical"; text: "Order"; on: !!page.v.order; onToggled: page.form.set("order", true) }
            Check { visible: page.form.kind === "physical"; text: "Product"; on: !!page.v.product; onToggled: page.form.set("product", true) }
            Check { visible: page.form.kind === "physical"; text: "Project"; on: !!page.v.projectType; onToggled: page.form.set("projectType", true) }
            Pick { visible: page.form.kind === "physical"; width: 120; model: page.form.kinds; value: page.v.kind || ""; onPicked: t => page.form.set("kind", t) }
            Pick { visible: page.form.kind === "physical"; width: 150; typed: true; model: page.form.slicers; value: page.v.slicer || ""; onPicked: t => page.form.set("slicer", t) }
            Pick { visible: page.form.kind === "physical"; width: 190; typed: true; model: page.form.printers; value: page.v.printer || ""; onPicked: t => page.form.set("printer", t) }
            Check { visible: page.form.kind === "physical"; text: "Preproduction"; on: !!page.v.preproduction; onToggled: on => page.form.set("preproduction", on) }
            Check { visible: page.form.kind === "physical"; text: "_LIBRARY"; locked: !!page.v.libraryLocked; on: !!page.v.library; onToggled: on => page.form.set("library", on) }
            Check { visible: page.form.kind === "photo"; text: "Import from card"; on: !!page.v.importCard; onToggled: on => page.form.set("importCard", on) }
            Field { visible: page.form.kind === "photo"; width: 160; text: page.v.importPath || ""; onTextEdited: page.form.set("importPath", text) }
            Check { visible: page.form.kind === "photo"; text: "Delete from card after copying"; on: !!page.v.deleteCard; onToggled: on => page.form.set("deleteCard", on) }
            Repeater {
                model: page.form.extras
                Row {
                    id: extra
                    required property var modelData
                    spacing: 6
                    Label { anchors.verticalCenter: parent.verticalCenter; text: extra.modelData.label }
                    Pick { typed: true; width: 160; model: extra.modelData.choices; value: page.v["extra:" + extra.modelData.name] || ""; onPicked: t => page.form.set("extra:" + extra.modelData.name, t) }
                }
            }
        }
        Flow {
            Layout.fillWidth: true
            visible: page.form.chips.length > 0
            spacing: 8
            Repeater {
                // By count: rebuilding a chip while its version is typed would drop the focus.
                model: page.form.chips.length
                Row {
                    id: chip
                    required property int index
                    readonly property var c: page.form.chips[index] || ({})
                    FlatButton { text: chip.c.name || ""; on: !!chip.c.on; onClicked: page.form.set("chip:" + chip.c.name, !chip.c.on) }
                    Field { width: 62; visible: !!chip.c.on; text: chip.c.version || ""; onTextEdited: page.form.set("version:" + chip.c.name, text) }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 14
            ColumnLayout {
                Layout.preferredWidth: 1
                Label { text: "Notes (optional)" }
                ScrollView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    background: Rectangle { color: Theme.raised; radius: 5 }
                    TextArea { id: notes; color: Theme.fg; wrapMode: Text.Wrap; font.pixelSize: 13; onTextChanged: if (page.form.ready) page.form.set("notes", text)
                               Connections { target: page.form; function onChanged() { notes.text = page.form.notes } } }
                }
            }
            ColumnLayout {
                Layout.preferredWidth: 2
                Label { text: "Preview" }
                ScrollView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    background: Rectangle { color: Theme.raised; radius: 5 }
                    TextArea { readOnly: true; activeFocusOnTab: false; color: Theme.muted; text: page.form.preview; font { family: Theme.mono; pixelSize: 13 } }
                }
            }
        }
        RowLayout {
            Label { Layout.fillWidth: true; text: Theme.keys("Ctrl+Enter: create  \u00b7  " + (page.form.subtypes.length > 1 ? "Ctrl+1 to " + page.form.subtypes.length + ": the kind  \u00b7  " : "") + "Esc: back") }
            FlatButton { text: "Browse\u2026"; onClicked: page.form.browse() }
            FlatButton { text: "Create project"; base: Theme.green; onClicked: page.form.create() }
        }
    }
}
