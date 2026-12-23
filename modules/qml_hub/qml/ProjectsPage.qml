import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    required property var hub
    readonly property var tracker: hub.tracker
    readonly property bool gridView: tracker.gridView
    readonly property var chosen: tracker.selectedIds
    signal touched()
    spacing: 12

    function reveal(fresh) {
        const view = gridView ? grid : list, line = tracker.selectedLine()
        view.forceLayout()
        if (fresh) view.positionViewAtBeginning()
        if (line >= 0) view.positionViewAtIndex(line, ListView.Contain)
        if (line >= 0 && line === view.count - 1) {        // with the room under it, clear of the + button
            view.positionViewAtEnd()
            view.forceLayout()              // before the last lines are made, Qt only guesses where they end
            view.positionViewAtEnd()
        }
    }
    function move(dx, dy, shift) { tracker.step(dx, dy, shift) }
    function edge(last) { tracker.edge(last) }
    function activate() { tracker.do("open") }
    function search() { searchField.forceActiveFocus(); searchField.selectAll() }
    function modifier(mouse) { return mouse.modifiers & Qt.ControlModifier ? "ctrl" : mouse.modifiers & Qt.ShiftModifier ? "shift" : "" }
    Connections {
        target: page.tracker
        function onReveal(fresh) { page.reveal(fresh) }
        function onListChanged() { if (!searchField.activeFocus) searchField.text = page.tracker.search }
    }
    onGridViewChanged: Qt.callLater(reveal, true)
    Component.onCompleted: reveal(true)

    RowLayout {
        spacing: 8
        Text { text: page.hub.title; color: Theme.fg; font { pixelSize: 22; bold: true } }
        Text { Layout.fillWidth: true; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: 13
               text: page.tracker.count + (page.tracker.count === 1 ? " project" : " projects")
                     + (page.tracker.selectedIds.length > 1 ? "  \u00b7  " + page.tracker.selectedIds.length + " selected" : "") }
        SizeSlider {
            from: page.gridView ? 260 : 100; to: page.gridView ? 560 : 200
            value: page.gridView ? page.tracker.cardWidth : page.tracker.listScale
            onMoved: page.tracker.setSetting(page.gridView ? "card_width" : "list_scale", Math.round(value))
        }
        FlatButton { text: page.gridView ? "List" : "Grid"; onClicked: page.tracker.setSetting("view_mode", page.gridView ? "list" : "grid") }
    }
    Flow {
        Layout.fillWidth: true
        spacing: 6
        Field {
            id: searchField
            width: 240
            placeholderText: "Search projects  ( / )"
            onTextEdited: page.tracker.setSearch(text)
            Keys.onEscapePressed: { clear(); page.tracker.setSearch(""); page.touched() }
            Keys.onReturnPressed: page.touched()
            Keys.onDownPressed: page.touched()
        }
        Item { width: 8; height: 1 }
        Repeater {
            model: [["personal", "Personal"], ["client", "Work"]]
            FlatButton { required property var modelData; text: modelData[1]; on: page.hub.scopes.includes(modelData[0]); onClicked: page.hub.toggleScope(modelData[0]) }
        }
        Item { width: 8; height: 1 }
        Repeater {
            model: [["active", "Active"], ["sandbox", "Sandbox"], ["archived", "Archive"]]
            FlatButton { required property var modelData; text: modelData[1]; on: page.tracker.statuses.includes(modelData[0]); onClicked: page.tracker.toggleStatus(modelData[0]) }
        }
        Item { width: 8; height: 1; visible: page.tracker.showSubtypes }
        Repeater {
            model: page.tracker.showSubtypes ? [["all", "All"], ["Order", "Order"], ["Product", "Product"], ["Project", "Project"]] : []
            FlatButton { required property var modelData; text: modelData[1]; on: page.tracker.subtype === modelData[0]; onClicked: page.tracker.setSubtype(modelData[0]) }
        }
    }
    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Rectangle {
            id: plus
            objectName: "newProject"
            z: 2
            anchors { right: parent.right; bottom: parent.bottom; rightMargin: 20; bottomMargin: 20 }
            width: 44; height: 44
            visible: page.tracker.canCreate
            color: plusArea.containsMouse ? Qt.lighter("#3fb950", 1.15) : "#3fb950"
            Rectangle { anchors.centerIn: parent; width: 20; height: 5; color: "white" }
            Rectangle { anchors.centerIn: parent; width: 5; height: 20; color: "white" }
            MouseArea { id: plusArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: page.hub.set_hint("New project (Ctrl+N)"); onExited: page.hub.set_hint(""); onClicked: page.hub.newProject() }
        }
        Text { visible: page.tracker.count === 0; anchors.horizontalCenter: parent.horizontalCenter; y: 40; text: "No projects found"; color: Theme.muted; font.pixelSize: 14 }

        ListView {                  // a line of cards each, under the heading of its year (or client)
            id: grid
            objectName: "grid"
            readonly property bool covers: page.tracker.showCovers
            readonly property int gap: 12
            readonly property real unit: Math.max(1, Math.min(1.6, page.tracker.cardWidth / 340))
            readonly property real room: width - 14         // the scroll bar's
            readonly property int columns: Math.max(1, Math.floor((room + gap) / (page.tracker.cardWidth + gap)))
            onColumnsChanged: page.tracker.setColumns(columns)
            Component.onCompleted: page.tracker.setColumns(columns)
            readonly property real cardWidth: Math.floor((room + gap) / columns) - gap
            readonly property real cardHeight: Math.round(covers ? cardWidth * 0.62 + 50 * unit : 66 * unit)
            anchors.fill: parent
            visible: page.gridView
            model: page.tracker.gridLines
            clip: true; currentIndex: -1
            reuseItems: true            // don't give such a view another model: Qt brings the kept lines back with their old contents
            cacheBuffer: 0              // no lines ahead: Qt warns when they go
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            footer: Item { width: 1; height: plus.visible ? 76 : 0 }        // the last row can scroll clear of the + button
            delegate: Item {
                id: line
                required property int index
                required property string heading
                required property int count
                required property var cells
                readonly property real above: heading ? (index ? 42 : 28) : 0
                width: grid.room; height: above + grid.cardHeight + grid.gap
                Text { id: title; visible: !!line.heading; y: line.above - 28; text: line.heading; textFormat: Text.PlainText; color: Theme.fg; font { pixelSize: 15; weight: Font.DemiBold } }
                Text { visible: title.visible; anchors { left: title.right; leftMargin: 10; baseline: title.baseline } text: line.count; color: Theme.faint; font.pixelSize: 13 }
                Repeater {
                    model: grid.columns
                    ProjectCard {
                        required property int index
                        x: index * (grid.cardWidth + grid.gap); y: line.above
                        width: grid.cardWidth; height: grid.cardHeight
                        project: line.cells[index]
                        chosen: visible && page.chosen.includes(p.pid)
                        cover: grid.covers; unit: grid.unit
                        onClicked: m => { page.touched(); page.tracker.choose(p.pid, page.modifier(m)) }
                        onOpened: page.tracker.openFolderOf(p.pid)
                    }
                }
            }
        }
        Item {                      // the timeline: a project a line, its year in the margin
            id: list
            anchors.fill: parent
            visible: !page.gridView
            readonly property real unit: page.tracker.listScale / 100
            readonly property bool byDate: page.tracker.sortColumn === "date"
            readonly property real nameX: 180 * unit
            readonly property real room: Math.min(width - 14 - nameX - 110 * unit, 860 * unit)      // for name, client and kind
            readonly property var at: [byDate ? 0 : 14 * unit, nameX, nameX + room * 0.42, nameX + room * 0.72, nameX + room]
            readonly property int count: rows.count
            function forceLayout() { rows.forceLayout() }
            function positionViewAtEnd() { rows.positionViewAtEnd() }
            function positionViewAtBeginning() { rows.positionViewAtBeginning() }
            function positionViewAtIndex(index, mode) { rows.positionViewAtIndex(index, mode) }
            Repeater {
                model: [["date", "Date"], ["project", "Project"], ["client", "Client"], ["", page.tracker.showCovers ? "Place" : "Kind"]]
                Text {
                    required property var modelData
                    required property int index
                    x: list.at[index]; height: 24; verticalAlignment: Text.AlignVCenter
                    text: modelData[1] + (page.tracker.sortColumn === modelData[0] ? page.tracker.sortReverse ? "  \u25be" : "  \u25b4" : "")
                    color: Theme.muted; font { pixelSize: 12; bold: true }
                    MouseArea { enabled: !!parent.modelData[0]; anchors { fill: parent; margins: -6 } cursorShape: Qt.PointingHandCursor; onClicked: page.tracker.sortBy(parent.modelData[0]) }
                }
            }
            ListView {
                id: rows
                objectName: "rows"
                anchors { fill: parent; topMargin: 32 }
                model: page.tracker.listLines
                clip: true; reuseItems: true; cacheBuffer: 0; currentIndex: -1
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                footer: Item { width: 1; height: plus.visible ? 76 : 0 }
                delegate: ProjectRow {
                    required property int index
                    required property var cells
                    width: ListView.view.width - 14
                    project: cells[0]; apart: heading !== "" && index > 0
                    chosen: page.chosen.includes(p.pid)
                    byDate: list.byDate; at: list.at; unit: list.unit
                    onClicked: m => { page.touched(); page.tracker.choose(p.pid, page.modifier(m)) }
                    onOpened: page.tracker.openFolderOf(p.pid)
                }
            }
        }
    }
}
