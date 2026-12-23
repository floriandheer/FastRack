import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: page
    required property var hub
    readonly property var box: hub.sandbox
    readonly property var p: box.details
    property alias side: panel
    signal touched()
    spacing: 0

    function sync() { grid.currentIndex = list.currentIndex = box.rows.find(box.selected) }
    function move(dx, dy) {
        const view = box.gridView ? grid : list
        if (!view.count) return
        if (!box.gridView && dx) {
            const row = box.rows.get(list.currentIndex)
            if (row.folder && row.open !== (dx > 0)) box.fold(row.path, dx > 0)
            else if (dx < 0) box.up()
            return
        }
        const target = view.currentIndex < 0 ? 0 : view.currentIndex + (box.gridView ? dx + dy * grid.columns : dy)
        if (target < 0 || target >= view.count) return
        box.select(box.rows.get(target).path)
        view.positionViewAtIndex(target, box.gridView ? GridView.Contain : ListView.Contain)
    }
    function activate() { box.activate(box.selected) }
    function search() { filter.forceActiveFocus(); filter.selectAll() }
    function refresh() { box.reload() }
    function toggleView() { box.setView("view_mode", box.gridView ? "list" : "grid") }
    function flushNote() { if (note.target) box.saveNote(note.target, note.text) }
    Connections { target: page.box; function onSelectionChanged() { page.sync(); page.loadNote() } function onChanged() { page.sync() } }
    // The editor keeps what is being typed until another version is opened.
    function loadNote() {
        const target = p.target || ""
        if (target === note.target) return
        const old = note.target, text = note.text
        note.target = target
        note.text = p.note || ""
        if (old) box.saveNote(old, text)
    }
    Component.onCompleted: { sync(); loadNote() }
    Component.onDestruction: flushNote()
    Shortcut { sequence: "Alt+Up"; onActivated: page.box.up() }
    Shortcut { sequence: "Ctrl+E"; onActivated: page.box.reveal(page.box.selected) }
    Shortcut { sequence: "Ctrl+S"; onActivated: page.flushNote() }

    Menu {
        id: menu
        property var row: ({})
        function show(row) { menu.row = row; popup() }
        MenuItem { text: menu.row.folder ? "Open folder" : "Open"; onTriggered: page.hub.openPath(menu.row.path) }
        MenuItem { text: "Show in Explorer   Ctrl+E"; onTriggered: page.box.reveal(menu.row.path) }
        MenuItem { text: "Copy path"; onTriggered: page.hub.copy(menu.row.path) }
        MenuItem { text: "Version up"; enabled: !menu.row.folder; onTriggered: page.box.versionUp() }
    }

    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.margins: 20
        spacing: 12
        RowLayout {
            spacing: 8
            Text { text: "Sandbox"; color: Theme.fg; font { pixelSize: 22; bold: true } }
            Places { hub: page.hub; compact: page.width < 1000 }
            Text { Layout.fillWidth: true; elide: Text.ElideRight; text: page.box.countText; color: Theme.muted; font.pixelSize: 13 }
            Field { id: filter; Layout.fillWidth: true; Layout.minimumWidth: 70; Layout.maximumWidth: 260; placeholderText: "Filter by name, tag or note  ( / )"; onTextEdited: page.box.setFilter(text)
                    Keys.onEscapePressed: { clear(); page.box.setFilter(""); page.touched() } Keys.onReturnPressed: page.touched(); Keys.onDownPressed: page.touched() }
            SizeSlider { from: page.box.gridView ? 100 : 80; to: page.box.gridView ? 225 : 200
                     value: page.box.gridView ? page.box.gridScale : page.box.listScale; onMoved: page.box.setView(page.box.gridView ? "grid_scale" : "list_scale", Math.round(value)) }
            FlatButton { text: page.box.gridView ? "List" : "Grid"; onClicked: page.toggleView() }
        }
        Row {
            visible: page.box.gridView && !page.box.filtering
            spacing: 4
            Repeater {
                model: page.box.crumbs
                FlatButton { required property var modelData; text: modelData.name; base: Theme.bg; onClicked: page.box.enter(modelData.path) }
            }
        }
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            Text { visible: page.box.rows.count === 0; y: 30; anchors.horizontalCenter: parent.horizontalCenter; color: Theme.muted; font.pixelSize: 14
                   text: page.box.missing ? "Folder not found: " + page.box.root : page.box.filtering ? "No matches" : "This folder is empty" }
            GridView {
                id: grid
                readonly property real card: 120 * page.box.gridScale / 100
                readonly property int columns: Math.max(1, Math.floor(width / cellWidth))
                anchors.fill: parent
                visible: page.box.gridView; model: visible ? page.box.rows : null
                onModelChanged: page.sync()
                cellWidth: card + 12; cellHeight: card * 0.9 + 12
                clip: true; reuseItems: true; currentIndex: -1; highlightFollowsCurrentItem: false
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {       // no card around it: only the hovered and the selected one have a background
                    id: cell
                    required property int index
                    required property string path
                    required property string name
                    required property string icon
                    required property color tint
                    required property string version
                    required property string tags
                    required property string sub
                    required property bool note
                    readonly property real unit: width / 120
                    width: grid.card; height: grid.card * 0.9
                    radius: 8
                    color: GridView.isCurrentItem ? Theme.picked : cellArea.containsMouse ? Theme.raised : "transparent"
                    border { width: GridView.isCurrentItem ? 2 : 0; color: Theme.accent }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: cell.icon; color: Theme.tint(cell.tint); font.pixelSize: 44 * cell.unit }
                    Text { anchors { right: parent.right; rightMargin: 3; top: parent.top; topMargin: 7 } text: cell.version + (cell.note ? " \u270e" : ""); color: Theme.muted; font.pixelSize: 9 * cell.unit }
                    Text { id: label; x: 6; y: 61 * cell.unit; width: parent.width - 12; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WrapAtWordBoundaryOrAnywhere; maximumLineCount: 2; elide: Text.ElideRight; textFormat: Text.PlainText; text: cell.name; color: Theme.fg; font { pixelSize: 10.5 * cell.unit; bold: true } }
                    Text { x: 6; width: parent.width - 12; anchors.top: label.bottom; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: cell.tags || cell.sub; color: Theme.muted; font.pixelSize: 9 * cell.unit }
                    MouseArea {
                        id: cellArea
                        anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                        onClicked: m => { page.touched(); page.box.select(cell.path); if (m.button === Qt.RightButton) menu.show(page.box.rows.get(cell.index)) }
                        onDoubleClicked: page.box.activate(cell.path)
                    }
                }
            }
            ListView {
                id: list
                readonly property real unit: page.box.listScale / 100
                anchors.fill: parent
                visible: !page.box.gridView; model: visible ? page.box.rows : null
                onModelChanged: page.sync()
                clip: true; reuseItems: true; currentIndex: -1
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: line
                    required property int index
                    required property string path
                    required property string name
                    required property string icon
                    required property color tint
                    required property string version
                    required property string tags
                    required property string sub
                    required property bool note
                    required property bool folder
                    required property bool open
                    required property int depth
                    width: ListView.view.width; height: 32 * list.unit; radius: 6
                    color: ListView.isCurrentItem ? Theme.picked : lineArea.containsMouse ? Theme.hover : "transparent"
                    MouseArea {
                        id: lineArea
                        anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                        onClicked: m => { page.touched(); page.box.select(line.path); if (m.button === Qt.RightButton) menu.show(page.box.rows.get(line.index)) }
                        onDoubleClicked: page.box.activate(line.path)
                    }
                    Text { x: 8 + line.depth * 20; anchors.verticalCenter: parent.verticalCenter; visible: line.folder; text: line.open ? "\u25be" : "\u25b8"; color: Theme.muted; font.pixelSize: 15 * list.unit
                           MouseArea { anchors { fill: parent; margins: -7 } onClicked: page.box.fold(line.path, !line.open) } }
                    Text { id: glyph; x: 26 + line.depth * 20; anchors.verticalCenter: parent.verticalCenter; text: line.icon; color: Theme.tint(line.tint); font.pixelSize: 14 * list.unit }
                    Text { x: glyph.x + 26 * list.unit; width: parent.width * 0.62 - x; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideMiddle; textFormat: Text.PlainText
                           text: line.name + (line.note ? "  \u270e" : "") + (line.sub ? "    " + line.sub : ""); color: Theme.fg; font.pixelSize: 13 * list.unit }
                    Text { x: parent.width * 0.64; anchors.verticalCenter: parent.verticalCenter; text: line.version; color: Theme.muted; font.pixelSize: 12 * list.unit }
                    Text { x: parent.width * 0.72; width: parent.width * 0.27; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: line.tags; color: Theme.accent; font.pixelSize: 12 * list.unit }
                }
            }
        }
    }

    NavPanel {
        id: panel
        Layout.fillHeight: true
        open: !page.hub.tracker.detailsCollapsed
        Heading { text: "SELECTED ITEM"; topPadding: 0 }
        Text { visible: !page.p.path; width: parent.width; wrapMode: Text.Wrap; text: "Select a file or folder to see its details."; color: Theme.muted; font.pixelSize: 13 }
        Column {
            visible: !!page.p.path
            width: parent.width; spacing: 10
            Text { width: parent.width; wrapMode: Text.WrapAtWordBoundaryOrAnywhere; textFormat: Text.PlainText; text: page.p.name || ""; color: Theme.fg; font { pixelSize: 17; bold: true } }
            PathRow { label: ""; path: page.p.path || ""; onClicked: page.box.reveal(path); onRightClicked: page.hub.copy(path) }
            Heading { text: "TAGS" }
            Row {
                spacing: 6
                Field { id: tagField; width: 220; placeholderText: "comma-separated"; onAccepted: page.box.saveTags(text)
                        Keys.onEscapePressed: page.touched()
                        readonly property string saved: page.p.tags || ""; readonly property string of: page.p.path || ""
                        onSavedChanged: text = saved; onOfChanged: text = saved; Component.onCompleted: text = saved }
                FlatButton { width: 68; text: "Save"; onClicked: page.box.saveTags(tagField.text) }
            }
            Flow {
                width: parent.width; spacing: 4
                Repeater {
                    model: page.box.knownTags
                    FlatButton { required property var modelData; height: 24; navigable: false; text: modelData.tag + " (" + modelData.count + ")"
                                 onClicked: { const now = tagField.text.split(",").map(t => t.trim()).filter(t => t); if (!now.includes(modelData.tag)) now.push(modelData.tag); tagField.text = now.join(", ") } }
                }
            }
            Column {
                visible: !page.p.folder
                width: parent.width; spacing: 6
                Heading { text: "VERSIONS" }
                FlatButton { width: parent.width; base: Theme.green; text: "Version up \u2192 " + (page.p.next || ""); onClicked: page.box.versionUp() }
                Repeater {
                    model: page.p.versions || []
                    Rectangle {
                        id: ver
                        required property var modelData
                        width: 294; height: 34; radius: 4
                        color: modelData.current ? Theme.picked : verArea.containsMouse ? Theme.hover : Theme.card
                        Text { x: 8; anchors.verticalCenter: parent.verticalCenter; text: ver.modelData.label + (ver.modelData.note ? " \u270e" : ""); color: Theme.fg; font.pixelSize: 12 }
                        Text { anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } text: ver.modelData.when + "  " + ver.modelData.size; color: Theme.muted; font.pixelSize: 11 }
                        MouseArea { id: verArea; anchors.fill: parent; hoverEnabled: true; onClicked: page.box.openNote(ver.modelData.path); onDoubleClicked: page.box.activate(ver.modelData.path) }
                    }
                }
                Heading { text: (page.p.noteTitle || "Note").toUpperCase() }
                ScrollView {
                    width: parent.width; height: 140
                    background: Rectangle { color: Theme.field; radius: 5; border.color: note.activeFocus ? Theme.accent : Theme.line }
                    TextArea { id: note; property string target: ""; color: Theme.fg; wrapMode: Text.Wrap; font { family: "Segoe UI"; pixelSize: 13 }
                               onActiveFocusChanged: if (!activeFocus) page.flushNote()
                               Keys.onEscapePressed: page.touched() }
                }
                Text { text: "Saved when you click away, or with Ctrl+S"; color: Theme.dim; font.pixelSize: 11 }
            }
        }
    }
}
