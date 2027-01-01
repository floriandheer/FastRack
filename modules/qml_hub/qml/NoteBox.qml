import QtQuick
import QtQuick.Controls

// The note of what is selected, the same for a project and a sandbox file. It saves by itself. `target` says whose note it is, `ready`
// that `note` was read; keep(target, text, base) saves it and says whether that worked. The marks and the buttons: qml_hub/notes.py.
Item {
    id: box
    required property var hub
    property string heading: "NOTES"
    property string target
    property bool ready: true
    property string note
    property string invite: "Write a note"
    property string where                   // the file, once it is there
    property var keep: (target, text, base) => true
    signal escaped()                         // Esc: the keys go back
    readonly property bool writing: area.activeFocus

    property string shown                   // whose note is in the box
    property string base                    // what is in its file
    readonly property var style: hub.notes.style(area.textDocument)
    property var marks: []                  // what holds where the cursor is

    function trimmed(a) { return a.replace(/\s+$/, "") }           // QML has no trimEnd()
    function same(a, b) { return trimmed(a) === trimmed(b) }
    function flush() {
        timer.stop()
        if (!shown || same(area.text, base)) return true
        const text = area.text
        if (!keep(shown, text, base)) return false
        base = text
        return true
    }
    function load() {
        if (target !== shown) {
            if (!flush()) hub.notes.rescue(area.text)
            shown = ""
            if (area.text) area.text = ""
            base = ""
            if (!ready || !target) return
            area.text = base = trimmed(note)
            shown = target
        } else if (ready && !same(note, base) && same(area.text, base)) {      // changed in another program
            const at = area.cursorPosition
            area.text = base = trimmed(note)
            area.cursorPosition = Math.min(at, area.length)
        }
        look()
    }
    function write() { area.forceActiveFocus(); if (!area.activeFocus) return; if (!area.selectedText && !area.cursorPosition) area.cursorPosition = area.length }
    function look() {
        style.lineOf(area.activeFocus ? area.cursorPosition : -1)
        marks = area.activeFocus ? style.at(area.selectionStart, area.selectionEnd) : []
    }
    function mark(kind) {
        if (area.readOnly) return
        area.forceActiveFocus()
        const now = style.toggle(kind, area.selectionStart, area.selectionEnd)
        area.select(now[0], now[1])
        look()
    }
    // Several of these change together: look once, when they all did. Not with Qt.callLater(), which also calls a box that is gone.
    onTargetChanged: loading.restart()
    onReadyChanged: loading.restart()
    onNoteChanged: loading.restart()
    Timer { id: loading; interval: 0; onTriggered: box.load() }
    Timer { id: looking; interval: 0; onTriggered: box.look() }
    Component.onCompleted: { colour(); load() }
    Component.onDestruction: flush()
    function colour() { style.paint(Theme.faint, Theme.accent, 13) }
    Connections { target: Theme; function onLightChanged() { box.colour() } }
    Connections { target: box.hub.notes; function onFlush() { box.flush() } }
    Timer { id: timer; objectName: "noteTimer"; interval: 1500; onTriggered: box.flush() }

    // A click anywhere else in the window leaves the box. It only looks on: what was clicked still gets the click, and a field the keys.
    Item {
        parent: { let top = box; while (top.parent) top = top.parent; return top }
        width: parent.width; height: parent.height; z: 1000
        visible: area.activeFocus
        PointHandler {
            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
            onActiveChanged: if (active && !box.contains(box.mapFromItem(null, point.scenePosition))) box.escaped()
        }
    }

    Heading { id: title; y: 0; height: 26; topPadding: 0; verticalAlignment: Text.AlignVCenter; text: box.heading }
    Row {
        anchors.right: parent.right
        spacing: 2
        Repeater {
            model: [["bold", "B", "Fat (Ctrl+B)"], ["italic", "I", "Cursive (Ctrl+I)"], ["strike", "S", "Struck out (Ctrl+Shift+X)"],
                    ["heading", "H", "A heading"], ["list", "\u2022", "A list. Enter goes on with it"], ["task", "\u2611", "Something to do. A click on its box ticks it"]]
            FlatButton {
                required property var modelData
                objectName: "note-" + modelData[0]
                width: 26; height: 26; navigable: false; enabledLook: !area.readOnly
                base: Theme.raised
                on: box.marks.includes(modelData[0])
                text: modelData[0] === "task" ? "" : modelData[1]; icon: modelData[0] === "task" ? modelData[1] : ""
                bold: modelData[0] === "bold" || modelData[0] === "heading"; italic: modelData[0] === "italic"; strikeout: modelData[0] === "strike"
                hint: modelData[2]; onHinted: t => box.hub.set_hint(t)
                onClicked: box.mark(modelData[0])
            }
        }
        FlatButton { objectName: "note-open"; visible: box.where !== ""; width: 26; height: 26; navigable: false; base: Theme.raised; icon: "\u2197"
                     hint: "Open " + box.where.split(/[\\/]/).pop() + " in its own program"; onHinted: t => box.hub.set_hint(t)
                     onClicked: { box.flush(); box.hub.openPath(box.where) } }
    }
    ScrollView {
        y: 32; width: parent.width; height: parent.height - y
        background: Rectangle { color: Theme.field; radius: 5; border.color: area.activeFocus ? Theme.accent : Theme.line }
        TextArea {
            id: area
            objectName: "noteArea"
            readOnly: box.shown === ""
            textFormat: TextEdit.PlainText
            color: Theme.fg; wrapMode: Text.Wrap; font.pixelSize: 13; selectByMouse: true
            selectionColor: Theme.primary; selectedTextColor: Theme.onColor
            placeholderText: box.ready ? box.invite : "Reading\u2026"; placeholderTextColor: Theme.dim
            onTextChanged: if (!box.same(text, box.base)) timer.restart()
            onCursorPositionChanged: looking.restart()
            onSelectedTextChanged: looking.restart()
            onActiveFocusChanged: { if (!activeFocus) box.flush(); box.look() }
            // A click on a link opens it. Which one is known when the button goes down: in the line you come in, the marks show and the text moves.
            property var pressed: null
            function linkAt(x, y) { return box.style.linkAt(x - leftPadding, y - topPadding) }
            onPressed: e => pressed = e.button === Qt.LeftButton && !(e.modifiers & Qt.ShiftModifier) ? { link: linkAt(e.x, e.y), x: e.x, y: e.y } : null
            onReleased: e => {
                const from = pressed
                pressed = null
                if (from && from.link.length && Math.abs(e.x - from.x) < 4 && Math.abs(e.y - from.y) < 4) { deselect(); box.hub.notes.openLink(from.link[0], from.link[1]) }
                else if (!readOnly && selectionStart === selectionEnd) box.style.tick(positionAt(e.x, e.y))
            }
            HoverHandler {
                id: pointer
                readonly property string link: hovered ? area.linkAt(point.position.x, point.position.y)[0] || "" : ""
                cursorShape: link ? Qt.PointingHandCursor : Qt.IBeamCursor
                onLinkChanged: box.hub.set_hint(link)
            }
            function kindOf(e) {
                if (!(e.modifiers & Qt.ControlModifier) || e.modifiers & Qt.AltModifier) return ""
                const shift = !!(e.modifiers & Qt.ShiftModifier)
                return !shift && e.key === Qt.Key_B ? "bold" : !shift && e.key === Qt.Key_I ? "italic" : shift && e.key === Qt.Key_X ? "strike" : !shift && e.key === Qt.Key_S ? "save" : ""
            }
            Keys.onShortcutOverride: e => e.accepted = kindOf(e) !== ""         // Ctrl+I is the full record elsewhere
            Keys.onPressed: e => {
                const kind = kindOf(e)
                if (kind) { e.accepted = true; kind === "save" ? box.flush() : box.mark(kind); return }
                if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && !e.modifiers && !readOnly && selectionStart === selectionEnd) {
                    const now = box.style.enter(cursorPosition)
                    if (now.length) { cursorPosition = now[0]; e.accepted = true }
                }
            }
            Keys.onEscapePressed: box.escaped()
        }
    }
}
