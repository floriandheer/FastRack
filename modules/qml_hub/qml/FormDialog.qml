import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Edits one item, or an ordered list of items (spec.items). See forms.py.
Popup {
    id: form
    required property var forms
    readonly property var spec: forms.spec
    readonly property bool many: spec.items !== undefined
    property var items: []
    property int at: -1
    property var v: ({})            // the values being edited
    signal closedAgain()
    anchors.centerIn: Overlay.overlay
    modal: true
    closePolicy: Popup.NoAutoClose
    visible: spec.title !== undefined
    width: Math.min(many ? 860 : 640, parent ? parent.width - 40 : 640)
    height: Math.min(implicitContentHeight + 44, parent ? parent.height - 40 : 700)
    padding: 22
    background: Rectangle { color: Theme.card; radius: 8; border.color: Theme.line }
    Overlay.modal: Rectangle { color: Theme.shade }

    onSpecChanged: {
        if (spec.title === undefined) return
        const list = spec.items !== undefined       // `many` only follows after this
        items = list ? spec.items.map(i => Object.assign({}, i)) : []
        at = list ? (items.length ? spec.start || 0 : -1) : 0
        v = list ? (items[at] || {}) : Object.assign({}, spec.values)
        fields.model = null
        fields.model = spec.fields
        Qt.callLater(focusFirst)
    }
    function focusFirst() { const f = fields.itemAt(0); if (f) f.start(); else body.forceActiveFocus() }
    readonly property string kind: spec.kindField ? (spec.kinds || {})[v[spec.kindField]] || "data" : ""
    function put(name, value) { v[name] = value; v = v; vChanged(); if (many) itemsChanged() }
    function pick(i) { at = i; v = items[i] || {}; fields.model = null; fields.model = spec.fields }
    function add() { items.push(Object.assign({key: "", name: spec.newLabel}, spec.newValues)); itemsChanged(); pick(items.length - 1); Qt.callLater(focusFirst) }
    function drop() { items.splice(at, 1); itemsChanged(); pick(Math.min(at, items.length - 1)) }
    function shift(d) { const to = at + d; if (to < 0 || to >= items.length) return; const x = items[at]; items[at] = items[to]; items[to] = x; itemsChanged(); at = to }
    function done(action) {
        if (action === "save" && spec.need && !(v[spec.need] || "").trim()) { focusFirst(); return }
        forms.finish(action, action === "save" ? JSON.stringify(many ? items : v) : "")
        closedAgain()
    }

    contentItem: ColumnLayout {
        id: body
        spacing: 12
        Keys.onEscapePressed: form.done("")
        Keys.onPressed: e => { if (e.key === Qt.Key_Return && (e.modifiers & Qt.ControlModifier)) { form.done("save"); e.accepted = true } }
        Text { Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText; text: form.spec.title || ""; color: Theme.fg; font { pixelSize: 18; bold: true } }
        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: form.spec.sub || ""; color: Theme.muted; font.pixelSize: 12 }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 16
            ColumnLayout {
                visible: form.many
                Layout.preferredWidth: 220; Layout.maximumWidth: 220
                ListView {
                    Layout.fillHeight: true; Layout.fillWidth: true; Layout.preferredHeight: 320
                    clip: true; model: form.items.length; currentIndex: form.at
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        required property int index
                        readonly property var item: form.items[index] || ({})
                        width: ListView.view.width; height: 32; radius: 4
                        color: form.at === index ? Theme.picked : "transparent"
                        Glyph { id: mark; x: 8; anchors.verticalCenter: parent.verticalCenter; text: parent.item.icon || ""; size: 14 }
                        Text { x: mark.text ? 34 : 8; width: parent.width - x - 8; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter; textFormat: Text.PlainText; text: parent.item.name || ""; color: Theme.fg; font.pixelSize: 13 }
                        MouseArea { anchors.fill: parent; onClicked: form.pick(parent.index) }
                    }
                }
                RowLayout {
                    spacing: 4
                    FlatButton { text: "+ New"; onClicked: form.add() }
                    FlatButton { text: "\u25b2"; implicitWidth: 32; enabledLook: form.at > 0; onClicked: form.shift(-1) }
                    FlatButton { text: "\u25bc"; implicitWidth: 32; enabledLook: form.at >= 0 && form.at < form.items.length - 1; onClicked: form.shift(1) }
                    FlatButton { text: "Delete"; ink: Theme.error; enabledLook: form.at >= 0; onClicked: form.drop() }
                }
            }
            ScrollView {
                id: scroller
                Layout.fillWidth: true; Layout.fillHeight: true
                Layout.preferredHeight: column.implicitHeight
                contentWidth: availableWidth
                visible: form.at >= 0
                Column {
                    id: column
                    width: scroller.availableWidth - 8
                    spacing: 9
                    Repeater {
                        id: fields
                        Row {
                            id: row
                            required property var modelData
                            readonly property var f: modelData
                            readonly property string value: { const x = form.v[f.name]; return x === undefined || x === null || Array.isArray(x) ? "" : String(x) }
                            readonly property string typed: f.kind
                            function start() { if (line.visible) line.forceActiveFocus(); else if (combo.visible) combo.forceActiveFocus() }
                            visible: !f.only || f.only.includes(form.kind)
                            spacing: 10
                            Text { width: 110; topPadding: 7; horizontalAlignment: Text.AlignRight; text: row.f.label; color: Theme.muted; font.pixelSize: 13 }
                            Column {
                                width: column.width - 120
                                spacing: 4
                                Row {
                                    spacing: 6
                                    Field {
                                        id: line
                                        visible: ["text", "short", "folder", "file", "suggest"].includes(row.typed)
                                        width: row.typed === "short" ? 70 : row.typed === "text" ? parent.parent.width : parent.parent.width - 130
                                        text: row.value
                                        onTextEdited: form.put(row.f.name, text)
                                    }
                                    FlatButton { visible: row.typed === "folder" || row.typed === "file"; text: "Browse\u2026"; onClicked: { const p = form.forms.browse(row.value, row.typed === "file"); if (p) form.put(row.f.name, p) } }
                                    Pick { visible: row.typed === "suggest" && row.f.choices.length > 0; width: 124; model: visible ? row.f.choices.map(c => c.label) : []; value: "Choose"; onPicked: t => form.put(row.f.name, t) }
                                    Pick {
                                        id: combo
                                        visible: row.typed === "pick"
                                        width: row.typed === "pick" ? parent.parent.width : 0
                                        model: visible ? row.f.choices.map(c => c.label) : []
                                        value: { const c = (row.f.choices || []).find(c => c.value === row.value); return c ? c.label : "" }
                                        onActivated: i => form.put(row.f.name, row.f.choices[i].value)
                                    }
                                }
                                Text { visible: !!row.f.hint; text: row.f.hint || ""; color: Theme.dim; font.pixelSize: 11 }
                                Rectangle {
                                    visible: row.typed === "long"
                                    width: parent.width; height: visible ? 100 : 0; radius: 5; color: Theme.field; border.color: area.activeFocus ? Theme.accent : Theme.line
                                    ScrollView {
                                        anchors.fill: parent
                                        TextArea { id: area; wrapMode: Text.Wrap; color: Theme.fg; font.pixelSize: 13
                                                   Component.onCompleted: text = row.value
                                                   onTextChanged: if (row.typed === "long" && text !== row.value) form.put(row.f.name, text) }
                                    }
                                }
                                Flow {
                                    visible: row.typed === "tools"
                                    width: parent.width; spacing: 4
                                    Repeater {
                                        model: row.typed === "tools" ? form.v[row.f.name] || [] : []
                                        FlatButton { required property string modelData; readonly property var known: row.f.choices.find(c => c.value === modelData)
                                                     text: (known ? known.label : "(missing tool)") + "   \u2715"
                                                     onClicked: form.put(row.f.name, form.v[row.f.name].filter(t => t !== modelData)) }
                                    }
                                }
                                Pick { visible: row.typed === "tools"; width: parent.width; model: visible ? row.f.choices.map(c => c.label) : []; value: "Add a tool\u2026"
                                       onActivated: i => { const now = form.v[row.f.name] || [], t = row.f.choices[i].value; if (!now.includes(t)) form.put(row.f.name, now.concat([t])) } }
                            }
                        }
                    }
                }
            }
        }
        RowLayout {
            spacing: 8
            FlatButton { visible: !!form.spec.delete; text: form.spec.delete || ""; ink: Theme.error; onClicked: form.done("delete") }
            Item { Layout.fillWidth: true }
            Text { text: Theme.keys("Ctrl+Enter: " + (form.spec.save || "save").toLowerCase() + "  \u00b7  Esc: cancel"); color: Theme.dim; font.pixelSize: 11 }
            FlatButton { text: "Cancel"; onClicked: form.done("") }
            FlatButton { text: form.spec.save || "Save"; base: Theme.green; onClicked: form.done("save") }
        }
    }
}
