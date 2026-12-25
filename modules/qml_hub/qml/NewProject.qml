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

    component Label: Text { color: Theme.muted; font.pixelSize: 13 }
    // One line of the form: its name, then its fields. These have a fixed width, so nothing moves while you type.
    component Line: Row {
        id: line
        property string label
        default property alias content: flow.data
        spacing: 8
        Label { width: fields.labels; height: 30; verticalAlignment: Text.AlignVCenter; text: line.label }
        Flow { id: flow; width: fields.width - fields.labels - 8; spacing: 8 }
    }
    component Paper: Rectangle { height: parent.height; radius: 8; color: Theme.card; border.color: Theme.line }

    ColumnLayout {
        visible: page.form.ready
        anchors { fill: parent; margins: 20 }
        spacing: 14
        RowLayout {
            spacing: 10
            FlatButton { objectName: "newBack"; text: "\u2039 Back"; hint: "Back without making it (Esc)"; onHinted: t => page.hub.set_hint(t); onClicked: { page.form.cancel(); page.closed() } }
            Glyph { text: page.form.icon; color: Theme.tint(page.form.color); size: 22 }
            Text { objectName: "newTitle"; Layout.fillWidth: true; elide: Text.ElideRight; text: page.form.title; color: Theme.fg; font { pixelSize: 22; bold: true } }
        }
        Flickable {             // scrolls when the window is too low for the whole form
            id: scroll
            objectName: "newScroll"
            Layout.fillWidth: true; Layout.fillHeight: true
            contentHeight: card.height + 14 + Math.max(120, height - card.height - 14)
            clip: true; interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            // The field that has the keyboard is in sight.
            readonly property Item typing: Window.activeFocusItem
            onTypingChanged: {
                for (let i = typing; i; i = i.parent) if (i === contentItem) {
                    const y = typing.mapToItem(contentItem, 0, 0).y
                    contentY = Math.max(0, Math.min(contentHeight - height, Math.max(y + Math.min(typing.height, height - 16) + 8 - height, Math.min(contentY, y - 8))))
                    return
                }
            }
            Rectangle {
                id: card
                width: scroll.width; height: fields.height + 16
                radius: 8; color: Theme.card
                border.color: Theme.line
                Column {
                    id: fields
                    readonly property int labels: 110
                    readonly property int wide: Math.min(420, width - labels - 8)
                    x: 14; y: 8; width: parent.width - 28
                    spacing: 8
                    Segments {              // the kinds of this category, the one made last chosen
                        objectName: "kinds"
                        visible: page.form.subtypes.length > 1
                        options: page.form.subtypes.map((s, i) => [s.key, s.name, "Ctrl+" + (i + 1) + "  \u00b7  What you typed stays"])
                        value: page.form.subtype
                        onPicked: key => page.form.choose(key)
                        onHinted: t => page.hub.set_hint(t)
                    }
                    Line {
                        label: "Client"
                        Field {
                            id: client
                            objectName: "newClient"
                            width: fields.wide
                            enabled: !page.v.personal
                            opacity: enabled ? 1 : 0.5
                            placeholderText: "One of your contacts, or a new name"
                            text: page.v.client || ""
                            onTextEdited: { page.form.set("client", text); suggestions.offer(text.trim() ? page.form.clients(text) : []) }
                            onActiveFocusChanged: if (!activeFocus) Qt.callLater(() => suggestions.names = [])
                            KeyNavigation.tab: page.form.kind === "photo" ? location : project      // Personal is one Shift+Tab back
                            Keys.onPressed: e => {
                                const open = suggestions.visible, plain = !(e.modifiers & (Qt.ControlModifier | Qt.AltModifier))
                                e.accepted = false
                                if (e.key === Qt.Key_Tab && open) suggestions.pick(suggestions.names[known.currentIndex])       // and on to the next field
                                else if (!plain) return
                                else if (e.key === Qt.Key_Down && !open) { const like = page.form.clients(text); suggestions.offer(like.length ? like : page.form.clients("")); e.accepted = true }
                                else if (!open) return
                                else if (e.key === Qt.Key_Down || e.key === Qt.Key_Up) { known.currentIndex = Math.max(0, Math.min(known.count - 1, known.currentIndex + (e.key === Qt.Key_Down ? 1 : -1))); e.accepted = true }
                                else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) { suggestions.pick(suggestions.names[known.currentIndex]); e.accepted = true }
                                else if (e.key === Qt.Key_Escape) { suggestions.names = []; e.accepted = true }
                            }
                            Popup {
                                id: suggestions
                                objectName: "newClients"
                                property var names: []
                                function offer(list) { names = list; known.currentIndex = 0; known.positionViewAtBeginning() }
                                function pick(name) { page.form.set("client", name); names = [] }
                                visible: names.length > 0 && client.activeFocus
                                y: client.height + 2; width: client.width; padding: 1
                                closePolicy: Popup.NoAutoClose
                                background: Rectangle { color: Theme.card; radius: 5; border.color: Theme.line }
                                contentItem: Column {
                                    ListView {
                                        id: known
                                        width: parent.width; height: Math.min(8, count) * 30
                                        clip: true; boundsBehavior: Flickable.StopAtBounds
                                        model: suggestions.names
                                        ScrollBar.vertical: ScrollBar {}
                                        delegate: Rectangle {
                                            id: contact
                                            required property string modelData
                                            required property int index
                                            objectName: "newContact"
                                            width: ListView.view.width; height: 30; radius: 4
                                            color: ListView.isCurrentItem ? Theme.picked : over.containsMouse ? Theme.hover : "transparent"
                                            Text { anchors { fill: parent; leftMargin: 9; rightMargin: 9 } verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: contact.modelData; color: Theme.fg; font.pixelSize: 13 }
                                            MouseArea { id: over; anchors.fill: parent; hoverEnabled: true; onClicked: suggestions.pick(contact.modelData) }
                                        }
                                    }
                                    Text { leftPadding: 9; height: 22; verticalAlignment: Text.AlignVCenter; text: "Tab or Enter: choose  \u00b7  Esc: keep what you typed"; color: Theme.dim; font.pixelSize: 11 }
                                }
                            }
                        }
                        Item { width: 4; height: 1 }
                        Check {
                            id: personal
                            objectName: "newPersonal"
                            visible: "personal" in page.v; text: "Personal"; on: !!page.v.personal
                            KeyNavigation.tab: client.KeyNavigation.tab; KeyNavigation.backtab: client
                            onToggled: on => page.form.set("personal", on)
                        }
                    }
                    Line {
                        visible: page.form.kind !== "photo"; label: "Project"
                        Field { id: project; KeyNavigation.backtab: personal; objectName: "newProject"; width: fields.wide; text: page.v.project || ""; onTextEdited: page.form.set("project", text); onAccepted: page.form.create() }
                    }
                    Line {
                        visible: page.form.kind === "photo"; label: "Location"
                        Field { id: location; KeyNavigation.backtab: personal; width: fields.wide; text: page.v.location || ""; onTextEdited: page.form.set("location", text) }
                    }
                    Line {
                        visible: page.form.kind === "photo"; label: "Activity / people"
                        Field { width: fields.wide; text: page.v.activity || ""; onTextEdited: page.form.set("activity", text); onAccepted: page.form.create() }
                    }
                    Line {
                        label: "Date"
                        Field { width: 120; text: page.v.date || ""; onTextEdited: page.form.set("date", text) }
                        Item { width: 4; height: 1 }
                        Row {
                            spacing: 16
                                Check { visible: "sandbox" in page.v; text: "Sandbox"; on: !!page.v.sandbox; onToggled: on => page.form.set("sandbox", on) }
                            Check { visible: page.form.kind === "physical"; text: "Preproduction"; on: !!page.v.preproduction; onToggled: on => page.form.set("preproduction", on) }
                            Check { visible: page.form.kind === "physical"; text: "_LIBRARY"; locked: !!page.v.libraryLocked; on: !!page.v.library; onToggled: on => page.form.set("library", on) }
                        }
                    }
                    Line {
                        visible: page.form.kind === "physical"; label: "For"
                        Row {
                            spacing: 16
                            Check { circle: true; text: "Order"; on: !!page.v.order; onToggled: page.form.set("order", true) }
                            Check { circle: true; text: "Product"; on: !!page.v.product; onToggled: page.form.set("product", true) }
                            Check { circle: true; text: "Project"; on: !!page.v.projectType; onToggled: page.form.set("projectType", true) }
                        }
                    }
                    Line {
                        visible: page.form.kind === "physical"; label: "Made with"
                        Pick { width: 110; model: page.form.kinds; value: page.v.kind || ""; onPicked: t => page.form.set("kind", t) }
                        Pick { width: 150; typed: true; model: page.form.slicers; value: page.v.slicer || ""; onPicked: t => page.form.set("slicer", t) }
                        Pick { width: 190; typed: true; model: page.form.printers; value: page.v.printer || ""; onPicked: t => page.form.set("printer", t) }
                    }
                    Line {
                        visible: page.form.kind === "photo"; label: "Card"
                        Check { text: "Import from card"; on: !!page.v.importCard; onToggled: on => page.form.set("importCard", on) }
                        Field { width: 160; text: page.v.importPath || ""; onTextEdited: page.form.set("importPath", text) }
                        Item { width: 4; height: 1 }
                        Check { text: "Delete from card after copying"; on: !!page.v.deleteCard; onToggled: on => page.form.set("deleteCard", on) }
                    }
                    Repeater {
                        model: page.form.extras
                        Line {
                            id: extra
                            required property var modelData
                            readonly property string key: "extra:" + modelData.name
                            readonly property bool chooses: modelData.choices.length > 0
                            label: modelData.label
                            Pick { visible: extra.chooses; typed: true; width: 240; model: extra.modelData.choices; value: page.v[extra.key] || ""; onPicked: t => page.form.set(extra.key, t) }
                            Field { visible: !extra.chooses; objectName: "new-" + extra.modelData.name; width: fields.wide; text: page.v[extra.key] || ""; onTextEdited: page.form.set(extra.key, text) }
                        }
                    }
                    Line {
                        visible: page.form.chips.length > 0; label: "Software"
                        Repeater {
                            // By count: rebuilding a chip while its version is typed would drop the focus.
                            model: page.form.chips.length
                            Row {
                                id: chip
                                required property int index
                                readonly property var c: page.form.chips[index] || ({})
                                spacing: 6
                                rightPadding: 10
                                Check { text: chip.c.name || ""; on: !!chip.c.on; onToggled: on => page.form.set("chip:" + chip.c.name, on) }
                                Field { width: 84; enabled: !!chip.c.on; opacity: enabled ? 1 : 0.5; text: chip.c.version || ""; onTextEdited: page.form.set("version:" + chip.c.name, text) }
                            }
                        }
                    }
                    Line {
                        label: "Folder"
                        Field { objectName: "newFolder"; width: Math.min(520, fields.wide + 100, fields.width - fields.labels - browse.width - 16); text: page.v.base || ""; onTextEdited: page.form.set("base", text) }
                        FlatButton { id: browse; text: "Browse\u2026"; onClicked: page.form.browse() }
                    }
                }
            }
            Row {
                y: card.height + 14
                width: scroll.width; height: Math.max(120, scroll.height - y)       // what the form leaves
                spacing: 14
                Paper {
                    width: Math.round((parent.width - 14) / 3)
                    border.color: notes.activeFocus ? Theme.accent : Theme.line
                    ScrollView {
                        anchors { fill: parent; margins: 4 }
                        TextArea { id: notes; background: null; color: Theme.fg; placeholderText: "Notes (optional)"; placeholderTextColor: Theme.dim; wrapMode: Text.Wrap; font.pixelSize: 13; onTextChanged: if (page.form.ready) page.form.set("notes", text)
                                   Connections { target: page.form; function onChanged() { notes.text = page.form.notes } } }
                    }
                }
                Paper {
                    width: parent.width - x
                    ScrollView {
                        anchors { fill: parent; margins: 4 }
                        TextArea { readOnly: true; background: null; activeFocusOnTab: false; color: Theme.muted; text: page.form.preview; font { family: Theme.mono; pixelSize: 13 } }
                    }
                }
            }
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            FlatButton { objectName: "newGo"; implicitWidth: 170; implicitHeight: 34; bold: true; text: "Create project"; base: Theme.green; onClicked: page.form.create() }
        }
    }
}
