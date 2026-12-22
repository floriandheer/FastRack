import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    required property var hub
    readonly property var tracker: hub.tracker
    readonly property bool gridView: tracker.gridView
    readonly property real cardSize: 120 * tracker.gridScale / 100
    readonly property real rowUnit: tracker.listScale / 100
    signal touched()
    spacing: 12

    function sync() { grid.currentIndex = list.currentIndex = tracker.projects.find(tracker.selected) }
    function move(dx, dy, shift) {
        const view = gridView ? grid : list
        if (!view.count) return
        const target = view.currentIndex < 0 ? 0 : view.currentIndex + (gridView ? dx + dy * grid.columns : dy)
        if (target < 0 || target >= view.count) return
        tracker.choose(tracker.projects.get(target).pid, shift ? "shift" : "")
        view.positionViewAtIndex(target, gridView ? GridView.Contain : ListView.Contain)
    }
    function edge(last) {
        const view = gridView ? grid : list
        if (!view.count) return
        const target = last ? view.count - 1 : 0
        tracker.choose(tracker.projects.get(target).pid, "")
        view.positionViewAtIndex(target, gridView ? GridView.Contain : ListView.Contain)
    }
    function activate() { tracker.do("open") }
    function search() { searchField.forceActiveFocus(); searchField.selectAll() }
    function modifier(mouse) { return mouse.modifiers & Qt.ControlModifier ? "ctrl" : mouse.modifiers & Qt.ShiftModifier ? "shift" : "" }
    Connections {
        target: page.tracker
        function onSelectionChanged() { page.sync() }
        function onListChanged() { if (!searchField.activeFocus) searchField.text = page.tracker.search }
    }
    Component.onCompleted: sync()

    RowLayout {
        spacing: 8
        Text { text: page.hub.title; color: Theme.fg; font { pixelSize: 22; bold: true } }
        Text { Layout.fillWidth: true; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: 13
               text: page.tracker.projects.count + (page.tracker.projects.count === 1 ? " project" : " projects")
                     + (page.tracker.selectedIds.length > 1 ? "  \u00b7  " + page.tracker.selectedIds.length + " selected" : "") }
        Slider {
            from: 100; to: page.gridView ? 225 : 200; stepSize: 5; Layout.preferredWidth: 110; focusPolicy: Qt.NoFocus
            value: page.gridView ? page.tracker.gridScale : page.tracker.listScale
            onMoved: page.tracker.setSetting(page.gridView ? "grid_scale" : "list_scale", Math.round(value))
        }
        FlatButton { text: page.gridView ? "List" : "Grid"; onClicked: page.tracker.setSetting("view_mode", page.gridView ? "list" : "grid") }
        FlatButton { text: "+ New project"; base: Theme.green; visible: page.tracker.canCreate; onClicked: page.hub.newProject() }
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
        Text { visible: page.tracker.projects.count === 0; anchors.horizontalCenter: parent.horizontalCenter; y: 40; text: "No projects found"; color: Theme.muted; font.pixelSize: 14 }

        GridView {
            id: grid
            readonly property int columns: Math.max(1, Math.floor(width / cellWidth))
            anchors.fill: parent
            visible: page.gridView
            model: page.gridView ? page.tracker.projects : null
            onModelChanged: page.sync()
            cellWidth: page.cardSize + 12; cellHeight: page.cardSize + 12
            clip: true; reuseItems: true; currentIndex: -1; highlightFollowsCurrentItem: false
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            delegate: Item {
                id: cell
                required property int index
                required property string pid
                required property string name
                required property string sub
                required property string date
                required property color tint
                required property string badge
                required property string variant
                required property bool archived
                required property bool sandbox
                required property bool starred
                width: page.cardSize; height: page.cardSize
                readonly property real unit: width / 120
                readonly property bool chosen: page.tracker.selectedIds.includes(pid)
                readonly property color bar: archived ? Qt.darker(tint, 2.6) : tint
                Rectangle {
                    anchors.fill: parent
                    color: cell.chosen ? Theme.picked : cardArea.containsMouse ? Theme.hover : Theme.card
                    border { width: cell.chosen ? 2 : 0; color: Theme.accent }
                }
                Rectangle { width: parent.width; height: 4 * cell.unit; color: cell.bar }
                Rectangle {
                    visible: cell.badge !== ""
                    width: tag.implicitWidth + 10; height: tag.implicitHeight + 2; color: cell.bar
                    Text { id: tag; anchors.centerIn: parent; text: cell.badge; color: "white"; font { pixelSize: 8 * cell.unit; bold: true } }
                }
                Text {
                    anchors { right: parent.right; rightMargin: 5; top: parent.top; topMargin: 5 * cell.unit }
                    text: (cell.archived ? "archived " : "") + (cell.sandbox ? "sandbox " : "") + (cell.starred ? "\u2605" : "")
                    color: cell.archived ? "#ff9a94" : Theme.star; font.pixelSize: 9 * cell.unit
                }
                Text {
                    y: 24 * cell.unit; x: 6; width: parent.width - 12
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; textFormat: Text.PlainText
                    text: cell.name; color: "white"; font { pixelSize: 11 * cell.unit; bold: true }
                }
                Column {
                    anchors { bottom: parent.bottom; bottomMargin: 7 * cell.unit; left: parent.left; right: parent.right; margins: 6 }
                    Text { visible: text !== ""; width: parent.width; horizontalAlignment: Text.AlignHCenter; text: cell.variant; color: Theme.accent; font.pixelSize: 9 * cell.unit }
                    Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: cell.sub; color: Theme.muted; font.pixelSize: 9.5 * cell.unit }
                    Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: cell.date; color: Theme.muted; font.pixelSize: 9.5 * cell.unit }
                }
                MouseArea {
                    id: cardArea
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: m => { page.touched(); page.tracker.choose(cell.pid, page.modifier(m)) }
                    onDoubleClicked: page.tracker.openFolderOf(cell.pid)
                }
            }
        }
        ListView {
            id: list
            readonly property real dateWidth: 110 * page.rowUnit
            anchors.fill: parent
            visible: !page.gridView
            model: page.gridView ? null : page.tracker.projects
            onModelChanged: page.sync()
            clip: true; reuseItems: true; currentIndex: -1
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            headerPositioning: ListView.OverlayHeader
            header: Rectangle {
                z: 2; width: list.width; height: 30; color: Theme.bg
                Repeater {
                    model: [["date", "Date"], ["client", "Client"], ["project", "Project"]]
                    Text {
                        required property var modelData
                        required property int index
                        x: [14, list.dateWidth, list.dateWidth + list.width * 0.3][index]
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData[1] + (page.tracker.sortColumn === modelData[0] ? page.tracker.sortReverse ? "  \u25be" : "  \u25b4" : "")
                        color: Theme.muted; font { pixelSize: 12; bold: true }
                        MouseArea { anchors { fill: parent; margins: -6 } cursorShape: Qt.PointingHandCursor; onClicked: page.tracker.sortBy(parent.modelData[0]) }
                    }
                }
            }
            delegate: Rectangle {
                id: entry
                required property int index
                required property string pid
                required property string name
                required property string client
                required property string date
                required property string variant
                required property color tint
                required property bool archived
                required property bool starred
                readonly property bool chosen: page.tracker.selectedIds.includes(pid)
                readonly property real px: 13 * page.rowUnit
                width: ListView.view.width; height: 32 * page.rowUnit
                color: chosen ? Theme.picked : entryArea.containsMouse ? Theme.hover : index % 2 ? Theme.raised : Theme.bg
                Rectangle { width: 3; height: parent.height; color: entry.tint }
                Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: entry.date; color: Theme.muted; font.pixelSize: entry.px }
                Text { x: list.dateWidth; width: parent.width * 0.3 - 10; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: entry.client; color: Theme.muted; font.pixelSize: entry.px }
                Text { x: list.dateWidth + parent.width * 0.3; width: parent.width - x - 100; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: (entry.starred ? "\u2605 " : "") + entry.name; color: entry.archived ? Theme.muted : Theme.fg; font.pixelSize: entry.px }
                Text { anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } text: entry.variant; color: Theme.accent; font.pixelSize: 11 * page.rowUnit }
                MouseArea {
                    id: entryArea
                    anchors.fill: parent; hoverEnabled: true
                    onClicked: m => { page.touched(); page.tracker.choose(entry.pid, page.modifier(m)) }
                    onDoubleClicked: page.tracker.openFolderOf(entry.pid)
                }
            }
        }
    }
}
