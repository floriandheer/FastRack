import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Settings (settings.py), in the place and the look of a tool's page: the sections on the left, what is in one on the right.
// There is no green button, because every change is saved at once.
FocusScope {
    id: page
    required property var hub
    required property var frame
    signal passed(var event)                // a key that isn't for this page

    readonly property string keysHere: "Up / Down: section  \u00b7  Tab: into it  \u00b7  /: search  \u00b7  " + (frame.undoes ? "Ctrl+Z: undo  \u00b7  " : "") + "Esc: back"
    function start() { nav.forceActiveFocus() }
    function search() { find.forceActiveFocus(); find.selectAll() }
    function step(by) {
        const keys = frame.sections.map(s => s.key), at = keys.indexOf(frame.section)
        find.text = ""
        frame.go_to(keys[Math.max(0, Math.min(keys.length - 1, at + by))])
    }

    Keys.onPressed: event => {
        const control = !!(event.modifiers & Qt.ControlModifier)
        event.accepted = true
        if (event.key === Qt.Key_Escape) { if (!nav.activeFocus) start(); else if (find.text) find.text = ""; else frame.close() }
        else if (control && event.key === Qt.Key_Z) frame.undo()
        else if (control || event.modifiers & Qt.AltModifier) event.accepted = false
        else if (event.key === Qt.Key_Up || event.key === Qt.Key_Down) { if (nav.activeFocus) step(event.key === Qt.Key_Up ? -1 : 1) }
        else if ((event.key === Qt.Key_Right || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && nav.activeFocus) into()
        else if (event.text === "/") search()
        else page.passed(event)
    }
    function into() { const next = nav.nextItemInFocusChain(true); if (next && inList(next)) next.forceActiveFocus(Qt.TabFocusReason) }
    function inList(item) { for (let i = item; i; i = i.parent) if (i === list.contentItem) return true; return false }

    // Tab goes on to what is below the edge: show it.
    Connections {
        target: page.Window.window
        function onActiveFocusItemChanged() {
            const item = page.Window.window ? page.Window.window.activeFocusItem : null
            if (!item || !page.inList(item)) return
            const at = item.mapToItem(list, 0, 0).y
            if (at < 0) list.contentY = Math.max(list.originY, list.contentY + at - 40)
            else if (at + item.height > list.height) list.contentY += at + item.height - list.height + 20
        }
    }
    Connections { target: page.frame; function onLeaving() { list.model = null } function onPlaced() { list.model = page.frame.rows; list.positionViewAtBeginning(); places.reveal() } }

    ColumnLayout {
        anchors { fill: parent; margins: 20 }
        spacing: 14
        RowLayout {
            spacing: 10
            FlatButton { objectName: "settingsBack"; text: "\u2039 Back"; hint: "Back to the page it was opened from (Esc)"; onHinted: t => page.hub.set_hint(t); onClicked: page.frame.close() }
            Glyph { text: "\u2699"; color: Theme.muted; size: 22 }
            Text { text: "Settings"; color: Theme.fg; font { pixelSize: 22; bold: true } }
            Text {
                objectName: "settingsResult"
                Layout.fillWidth: true; topPadding: 6; horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight; textFormat: Text.PlainText
                text: page.frame.result ? (({good: "\u2713  ", error: "!  ", warning: "!  "})[page.frame.tone] || "") + page.frame.result : "Every change is saved at once"
                color: ({good: Theme.good, error: Theme.error, warning: Theme.warning})[page.frame.tone] || Theme.muted; font.pixelSize: 13
            }
            FlatButton { objectName: "settingsUndo"; visible: page.frame.undoes !== ""; text: "Undo"; hint: "Back as it was: " + page.frame.undoes + " (Ctrl+Z)"; onHinted: t => page.hub.set_hint(t); onClicked: page.frame.undo() }
            FlatButton { objectName: "settingsMore"; text: "More\u2026"; hint: "The Settings window as it was before"; onHinted: t => page.hub.set_hint(t); onClicked: page.frame.more() }
        }
        RowLayout {
            spacing: 14
            Rectangle {
                Layout.preferredWidth: page.width < 700 ? 160 : 190; Layout.fillHeight: true
                radius: 8; color: Theme.card
                border.color: nav.activeFocus ? Theme.accent : Theme.line
                Field {
                    id: find
                    objectName: "settingsFind"
                    x: 10; y: 10; width: parent.width - 20
                    placeholderText: "Search settings"
                    onTextChanged: page.frame.search(text)
                    Keys.onDownPressed: page.into()
                    Keys.onReturnPressed: page.into()
                    Keys.onEscapePressed: { text = ""; page.start() }
                }
                Flickable {
                    id: places
                    anchors { fill: parent; leftMargin: 6; rightMargin: 6; topMargin: 50; bottomMargin: 6 }
                    clip: true; boundsBehavior: Flickable.StopAtBounds
                    contentHeight: names.height
                    function reveal() {
                        const y = page.frame.sections.findIndex(s => s.key === page.frame.section) * 34
                        if (y >= 0) contentY = Math.max(0, Math.min(contentHeight - height, Math.max(y + 34 - height, Math.min(contentY, y))))
                    }
                    onHeightChanged: reveal()
                    Item {
                        id: nav
                        objectName: "settingsSections"
                        width: places.width; height: names.height
                        focus: true
                        activeFocusOnTab: true
                        Column {
                            id: names
                            width: parent.width
                            Repeater {
                                model: page.frame.sections
                                Rectangle {
                                    id: name
                                    required property var modelData
                                    readonly property bool on: page.frame.section === modelData.key
                                    objectName: "section-" + modelData.key
                                    width: names.width; height: 34; radius: 5
                                    color: on ? Theme.picked : area.containsMouse ? Theme.hover : "transparent"
                                    Glyph { x: 8; anchors.verticalCenter: parent.verticalCenter; text: name.modelData.icon; color: name.on ? Theme.accent : Theme.muted; size: 15 }
                                    Text { x: 36; width: parent.width - 42; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; text: name.modelData.title; color: Theme.fg; font.pixelSize: 13 }
                                    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                onClicked: { nav.forceActiveFocus(); find.text = ""; page.frame.go_to(name.modelData.key) } }
                                }
                            }
                        }
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true; Layout.fillHeight: true
                radius: 8; color: Theme.card
                border.color: Theme.line
                Text {
                    objectName: "settingsEmpty"
                    visible: list.count === 0
                    anchors.centerIn: parent
                    text: "No setting has these words."; color: Theme.muted; font.pixelSize: 13
                }
                Text { x: 18; y: 14; width: parent.width - 38; elide: Text.ElideRight; text: page.frame.about; color: Theme.muted; font.pixelSize: 13 }
                ListView {
                    id: list
                    objectName: "settingsRows"
                    anchors { fill: parent; leftMargin: 18; rightMargin: 6; topMargin: page.frame.about ? 36 : 6; bottomMargin: 6 }
                    bottomMargin: 20
                    clip: true
                    model: page.frame.rows
                    boundsBehavior: Flickable.StopAtBounds
                    cacheBuffer: 1200
                    ScrollBar.vertical: ScrollBar { policy: list.contentHeight > list.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff; width: 8 }
                    delegate: SettingsRow { width: list.width - 20; frame: page.frame; hub: page.hub; onIconAsked: (id, name, at) => icons.ask(id, name, at) }
                }
            }
        }
    }

    // The icons to choose from, under the one you clicked.
    Popup {
        id: icons
        objectName: "settingsIcons"
        property string row
        property string name
        function ask(id, called, at) {
            row = id; name = called
            const spot = at.mapToItem(page, 0, at.height + 4)
            x = Math.min(spot.x, page.width - width - 10); y = spot.y + height > page.height ? Math.max(10, spot.y - height - at.height - 8) : spot.y
            open()
            typed.text = ""
            grid.forceActiveFocus()
        }
        function take(text) { if (text) page.frame.put(row, name, text); close() }
        width: 372; height: 292; padding: 10
        modal: true; focus: true
        background: Rectangle { radius: 8; color: Theme.card; border.color: Theme.line }
        Overlay.modal: Item {}
        onClosed: page.start()
        GridView {
            id: grid
            width: parent.width; height: 228
            clip: true; focus: true
            cellWidth: 35; cellHeight: 35
            model: page.frame.icons
            Keys.onReturnPressed: icons.take(model[currentIndex])
            delegate: Rectangle {
                id: choice
                required property string modelData
                required property int index
                width: 33; height: 33; radius: 5
                color: choiceArea.containsMouse || grid.activeFocus && grid.currentIndex === index ? Theme.hover : "transparent"
                Glyph { anchors.centerIn: parent; text: choice.modelData; color: Theme.fg; size: 18 }
                MouseArea { id: choiceArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: icons.take(choice.modelData) }
            }
        }
        Row {
            y: 238; spacing: 8
            Text { height: 30; verticalAlignment: Text.AlignVCenter; text: "Or another one"; color: Theme.muted; font.pixelSize: 13 }
            Field { id: typed; objectName: "settingsIcon"; width: 60; onAccepted: icons.take(text) }
        }
    }
}
