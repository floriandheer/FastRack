import QtQuick

// One line of Settings: its name, what to fill in or choose, buttons, and how it is now. See row() in settings_pages.py.
Item {
    id: line
    required property string id
    required property string kind
    required property string label
    required property string mark
    required property string color
    required property var cells
    required property var buttons
    required property string hint
    required property string note
    required property string tone
    required property int index
    required property var frame
    required property var hub
    signal iconAsked(string id, string name, var at)

    readonly property bool isHead: kind !== "row"
    readonly property bool narrow: width < 480
    readonly property int indent: isHead || narrow && !label ? 0 : narrow ? 100 : mark ? 190 : 150
    readonly property color noteInk: ({good: Theme.good, error: Theme.error, warning: Theme.warning})[tone] || Theme.muted
    objectName: "setting-" + id
    height: isHead ? (index ? 44 : 34) + (kind === "page" ? 8 : 0) : Math.max(30, body.height) + 8

    Rectangle { visible: line.kind === "page" && line.index > 0; y: 8; width: parent.width; height: 1; color: Theme.line }
    Text {
        id: heading
        visible: line.isHead
        anchors { bottom: parent.bottom; bottomMargin: 8 }
        text: line.label; color: line.kind === "page" ? Theme.muted : Theme.fg; font { pixelSize: line.kind === "page" ? 12 : 13; bold: true }
    }
    Text {
        visible: line.isHead && text !== ""
        anchors { left: heading.right; leftMargin: 12; right: parent.right; rightMargin: headButtons.width + 12; baseline: heading.baseline }
        elide: Text.ElideRight; textFormat: Text.PlainText; text: line.hint; color: Theme.dim; font.pixelSize: 11
    }
    Row {
        id: headButtons
        anchors { right: parent.right; bottom: parent.bottom; bottomMargin: 2 }
        spacing: 8
        Repeater { model: line.isHead ? line.buttons.length : 0; Press {} }
    }

    Glyph { visible: !line.isHead && line.mark !== ""; x: 0; y: 7; text: line.mark; size: 15; color: line.color ? Theme.tint(line.color) : line.tone ? line.noteInk : Theme.muted }
    Text { visible: !line.isHead; x: line.mark ? 24 : 0; width: line.indent - x - 10; height: 30; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; textFormat: Text.PlainText
           text: line.label; color: line.cells.length ? Theme.muted : Theme.fg; font.pixelSize: 13 }
    Column {
        id: body
        visible: !line.isHead
        x: line.indent; width: parent.width - x
        spacing: 2
        Flow {
            width: parent.width
            spacing: 8
            Repeater { model: line.isHead ? 0 : line.cells.length; Cell {} }
            Repeater { model: line.isHead ? 0 : line.buttons.length; Press {} }
            Text { id: beside; visible: line.note !== "" && line.cells.length === 0 && line.buttons.length > 0 && fits; readonly property bool fits: implicitWidth < 380
                   height: 30; verticalAlignment: Text.AlignVCenter; textFormat: Text.PlainText; text: line.note; color: line.noteInk; font.pixelSize: 12 }
        }
        Text { visible: line.note !== "" && !beside.visible; width: parent.width; topPadding: line.cells.length + line.buttons.length ? 0 : 7; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: line.note; color: line.noteInk; font.pixelSize: 12 }
        Text { visible: line.hint !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: line.hint; color: Theme.dim; font.pixelSize: 11 }
    }

    component Press: FlatButton {
        required property int index
        readonly property var b: line.buttons[index] || {}
        objectName: "press-" + line.id + "-" + (b.name || "")
        text: b.text || ""; hint: b.hint || ""
        enabledLook: !b.off
        activeFocusOnTab: !b.off; focused: activeFocus
        Keys.onSpacePressed: clicked()
        Keys.onReturnPressed: clicked()
        onHinted: t => line.hub.set_hint(t)
        onClicked: { forceActiveFocus(); line.frame.press(line.id, b.name) }
    }

    component Cell: Row {
        id: cell
        required property int index
        readonly property var c: line.cells[index] || ({name: "", kind: "", value: "", width: 0, hint: "", unit: "", called: "", choices: []})
        readonly property bool typing: ["text", "secret", "folder", "file"].includes(c.kind)
        readonly property string at: "set-" + line.id + "-" + c.name
        function put(value) { line.frame.put(line.id, c.name, value) }
        spacing: 8
        Loader {
            active: cell.typing
            visible: active
            sourceComponent: Field {
                id: field
                objectName: cell.at
                property bool changed: false
                readonly property string saved: String(cell.c.value)
                width: Math.max(40, Math.min(cell.c.width, line.width - line.indent - (cell.c.kind === "folder" || cell.c.kind === "file" ? 90 : 0)))
                echoMode: cell.c.kind === "secret" && !shown.on ? TextInput.Password : TextInput.Normal
                placeholderText: cell.c.hint
                onSavedChanged: if (!changed) text = saved
                Component.onCompleted: text = saved
                onTextEdited: { changed = true; line.frame.typed(line.id, cell.c.name, text) }
                onEditingFinished: if (changed) { changed = false; cell.put(text); text = Qt.binding(() => field.saved) }
                Keys.onEscapePressed: event => { if (changed) { changed = false; text = saved; line.frame.typed("", "", "") } event.accepted = false }
            }
        }
        FlatButton { visible: cell.c.kind === "folder" || cell.c.kind === "file"; activeFocusOnTab: visible; focused: activeFocus; text: "Browse\u2026"; Keys.onSpacePressed: clicked(); Keys.onReturnPressed: clicked()
                     onClicked: line.frame.browse(line.id, cell.c.name) }
        Check { id: shown; visible: cell.c.kind === "secret"; text: "Show"; onToggled: on => shown.on = on }
        Check { objectName: cell.at; visible: cell.c.kind === "check"; text: cell.c.called; on: cell.c.value === true; onToggled: on => cell.put(on) }
        Segments {
            id: segments
            objectName: cell.at
            readonly property int now: options.findIndex(o => o[0] === value)
            visible: cell.c.kind === "choice"; options: visible ? cell.c.choices : []; value: visible ? cell.c.value : ""
            activeFocusOnTab: visible
            border.color: activeFocus ? Theme.accent : Theme.line
            Keys.onLeftPressed: if (now > 0) picked(options[now - 1][0])
            Keys.onRightPressed: if (now < options.length - 1) picked(options[now + 1][0])
            onPicked: key => cell.put(key); onHinted: t => line.hub.set_hint(t)
        }
        Pick { objectName: cell.at; visible: cell.c.kind === "pick"; width: cell.c.width || 1; model: visible ? cell.c.choices : []; value: visible ? cell.c.value : ""; onPicked: text => cell.put(text) }
        Rectangle {
            id: swatch
            objectName: cell.at
            readonly property bool icon: cell.c.kind === "icon"
            function use() { if (icon) line.iconAsked(line.id, cell.c.name, swatch); else line.frame.browse(line.id, cell.c.name) }
            visible: icon || cell.c.kind === "color"
            width: icon ? 34 : 30; height: 30; radius: 5
            activeFocusOnTab: visible
            Keys.onSpacePressed: use()
            Keys.onReturnPressed: use()
            color: icon ? swatchArea.containsMouse ? Theme.hover : Theme.field : visible ? cell.c.value : "transparent"
            border { width: activeFocus ? 2 : 1; color: activeFocus ? Theme.accent : Theme.line }
            Glyph { visible: swatch.icon; anchors.centerIn: parent; text: swatch.icon ? cell.c.value : ""; color: Theme.tint(line.color || Theme.fg); size: 17 }
            MouseArea { id: swatchArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: line.hub.set_hint(swatch.icon ? "Choose an icon" : "Choose a colour"); onExited: line.hub.set_hint(""); onClicked: { swatch.forceActiveFocus(); swatch.use() } }
        }
        Text { visible: text !== ""; height: 30; verticalAlignment: Text.AlignVCenter; text: cell.c.unit; color: Theme.dim; font.pixelSize: 12 }
    }
}
