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
    signal back()
    signal moreAsked(point at)
    // A right-click on one of the selected ones is about all of them; on another it selects that one first.
    function more(pid, at) { touched(); if (!chosen.includes(pid)) tracker.choose(pid, ""); moreAsked(at) }
    spacing: 12

    function reveal(fresh) {
        if (!views.roomy) return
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

    RowLayout {
        spacing: 8
        FlatButton { id: backButton; objectName: "back"; visible: page.hub.backLabel !== ""; text: "\u2039  " + page.hub.backLabel; hint: "Back to " + page.hub.backLabel + " (Backspace)"
                     onHinted: t => page.hub.set_hint(t); onClicked: { page.hub.set_hint(""); page.back() } }
        Text { id: title; Layout.fillWidth: true; Layout.maximumWidth: implicitWidth; Layout.minimumWidth: Math.min(implicitWidth, 90)
               text: page.hub.title; elide: Text.ElideRight; color: Theme.fg; font { pixelSize: 22; bold: true } }
        Places { id: places; hub: page.hub; compact: page.width < 820 }
        Item { visible: page.width < 400; Layout.fillWidth: true }
        Text { visible: page.width >= 400; Layout.fillWidth: true; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: 13
               text: page.tracker.count + (page.tracker.count === 1 ? " project" : " projects")
                     + (page.tracker.selectedIds.length > 1 ? "  \u00b7  " + page.tracker.selectedIds.length + " selected" : "") }
        Field {
            id: searchField
            objectName: "search"
            Layout.preferredWidth: Math.max(70, Math.min(260, page.width - title.implicitWidth - places.width - (backButton.visible ? backButton.width + 8 : 0) - 270))
            placeholderText: "Search  ( / )"
            onTextEdited: page.tracker.setSearch(text)
            Keys.onEscapePressed: { clear(); page.tracker.setSearch(""); page.touched() }
            Keys.onReturnPressed: page.touched()
            Keys.onDownPressed: page.touched()
        }
        SizeSlider {
            visible: page.width >= 400
            from: page.gridView ? 260 : 100; to: page.gridView ? 560 : Math.max(105, Math.min(200, Math.round(list.fits * 100)))
            value: page.gridView ? page.tracker.cardWidth : page.tracker.listScale
            onMoved: page.tracker.setSetting(page.gridView ? "card_width" : "list_scale", Math.round(value))
        }
        ViewButton { hub: page.hub; gridView: page.gridView; onClicked: page.tracker.setSetting("view_mode", page.gridView ? "list" : "grid") }
    }
    Flow {                          // the filters: one choice each. The keys 1 to 7 are in this order
        Layout.fillWidth: true
        spacing: 10
        Segments {
            objectName: "scopeFilter"
            options: [["personal", "Personal", "Only personal projects (1)"], ["client", "Work", "Only work projects (2)"], ["all", "All", "Personal and work projects (3)"]]
            value: page.hub.scopes.length === 1 ? page.hub.scopes[0] : "all"
            onPicked: key => page.hub.setScopes(key === "all" ? ["personal", "client"] : [key])
            onHinted: t => page.hub.set_hint(t)
        }
        Segments {
            objectName: "statusFilter"
            options: [["active", "Active", "Only active projects (4)"], ["sandbox", "Sandbox", "Only sandbox projects (5)"], ["archived", "Archive", "Only archived projects (6)"], ["all", "All", "Active, sandbox and archived projects (7)"]]
            value: page.tracker.status
            onPicked: key => page.tracker.setStatus(key)
            onHinted: t => page.hub.set_hint(t)
        }
        Segments {
            objectName: "subtypeFilter"
            visible: page.tracker.showSubtypes
            options: [["Order", "Order"], ["Product", "Product"], ["Project", "Project"], ["all", "All"]]
            value: page.tracker.subtype
            onPicked: key => page.tracker.setSubtype(key)
        }
    }
    Item {
        id: views
        // While the window opens there is no room yet. A view that is scrolled then can stay empty: Qt keeps its lines but shows none.
        readonly property bool roomy: width > 0 && height > 0
        onRoomyChanged: Qt.callLater(page.reveal, true)
        Layout.fillWidth: true
        Layout.fillHeight: true
        Rectangle {                 // over the list, so small: it says what it is for under the mouse
            id: plus
            objectName: "newProject"
            z: 2
            anchors { right: parent.right; bottom: parent.bottom; rightMargin: 26; bottomMargin: 20 }
            width: plusArea.containsMouse ? 60 + plusLabel.implicitWidth : 44; height: 44; radius: 10
            visible: page.tracker.canCreate
            color: plusArea.containsMouse ? Theme.lit(Theme.button) : Theme.button
            Behavior on width { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            Behavior on color { ColorAnimation { duration: 90 } }
            Rectangle { z: -1; anchors { fill: parent; margins: -3 } radius: 13; color: Theme.bg }      // clear of the card under it
            Rectangle { x: 14; y: 21; width: 16; height: 2; radius: 1; color: Theme.on(Theme.button) }
            Rectangle { x: 21; y: 14; width: 2; height: 16; radius: 1; color: Theme.on(Theme.button) }
            Text { id: plusLabel; x: 44; width: Math.max(0, parent.width - x); height: parent.height; verticalAlignment: Text.AlignVCenter; clip: true
                   text: "New project"; color: Theme.on(Theme.button); font.pixelSize: 13 }
            MouseArea { id: plusArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: page.hub.set_hint("New project (Ctrl+N)"); onExited: page.hub.set_hint(""); onClicked: page.hub.newProject() }
        }
        Text { visible: page.tracker.count === 0; anchors.horizontalCenter: parent.horizontalCenter; y: 40; text: "No projects found"; color: Theme.muted; font.pixelSize: 13 }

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
                Text { id: title; visible: !!line.heading; y: line.above - 28; text: line.heading; textFormat: Text.PlainText; color: Theme.fg; font { pixelSize: 13; weight: Font.DemiBold } }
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
                        onMoreAsked: at => page.more(p.pid, at)
                    }
                }
            }
        }
        Item {                      // the timeline: a project a line, its year in the margin
            id: list
            anchors.fill: parent
            visible: !page.gridView
            // Little room: smaller lines than asked for, then the kind as an icon only, then just the names.
            readonly property real fits: Math.max(0.8, (width - 14) / 670)
            readonly property real unit: Math.min(page.tracker.listScale / 100, fits)
            readonly property int detail: width < 480 * unit ? 0 : width < 700 * unit ? 1 : 2
            readonly property bool byDate: page.tracker.sortColumn === "date"
            readonly property real nameX: 180 * unit
            readonly property real room: Math.min(width - 14 - nameX - (detail ? 110 : 30) * unit, 860 * unit)      // for name, client and kind
            readonly property var at: [byDate ? 0 : 14 * unit, nameX, nameX + room * [1, 0.55, 0.42][detail], nameX + room * [1, 0.92, 0.72][detail], nameX + room]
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
                    visible: index < list.detail + 2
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
                    byDate: list.byDate; at: list.at; unit: list.unit; detail: list.detail
                    onClicked: m => { page.touched(); page.tracker.choose(p.pid, page.modifier(m)) }
                    onOpened: page.tracker.openFolderOf(p.pid)
                        onMoreAsked: at => page.more(p.pid, at)
                }
            }
        }
    }
}
