import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    required property var hub
    required property string logo

    property string panel: "categories"     // what the arrow keys move in
    property bool gridView: true
    property real cardSize: 150
    property bool showSidebar: true
    property bool showDetails: true

    readonly property color bg: "#0d1117"
    readonly property color raised: "#161b22"
    readonly property color hover: "#262c36"
    readonly property color line: "#30363d"
    readonly property color fg: "#f0f6fc"
    readonly property color muted: "#a5b1c2"
    readonly property color accent: "#58a6ff"
    readonly property color picked: "#1c314b"

    width: 1300; height: 850
    minimumWidth: 900; minimumHeight: 600
    title: "FastRack QML prototype"
    color: bg
    visible: true
    font.family: "Segoe UI"

    function activeView() {
        return hub.view === "overview" ? boardList : hub.view !== "projects" ? null : gridView ? grid : list
    }
    function syncSelection() {
        boardList.currentIndex = hub.boardIndex(hub.selected)
        grid.currentIndex = list.currentIndex = hub.projectIndex(hub.selected)
    }
    function move(dx, dy) {
        if (panel === "categories") { hub.stepCategory(dy || dx); return }
        const view = activeView()
        if (!view || !view.count) return
        const step = view === grid ? dx + dy * grid.columns : dy
        const target = view.currentIndex + step
        if (target < 0 || target >= view.count) return
        view.currentIndex = target
        view.positionViewAtIndex(target, view === grid ? GridView.Contain : ListView.Contain)
        hub.select(view.model.data(view.model.index(target, 0), Qt.UserRole + 1))
    }

    Connections {
        target: root.hub
        function onDetailsChanged() { root.syncSelection() }
        function onProjectsChanged() { root.syncSelection() }
        function onBoardChanged() { root.syncSelection() }
    }

    Item {
        id: keys
        anchors.fill: parent
        focus: true
        Component.onCompleted: root.syncSelection()

        Keys.onPressed: event => {
            const shift = event.modifiers & Qt.ShiftModifier
            const jump = {[Qt.Key_V]: "VISUAL", [Qt.Key_R]: "REALTIME", [Qt.Key_A]: "AUDIO", [Qt.Key_P]: "PHYSICAL",
                          [Qt.Key_H]: "PHOTO", [Qt.Key_W]: "WEB", [Qt.Key_B]: "BUSINESS", [Qt.Key_D]: "DATA",
                          [Qt.Key_O]: "OVERVIEW"}
            event.accepted = true
            if (event.modifiers & Qt.ControlModifier) {
                if (event.key === Qt.Key_F) search.forceActiveFocus()
                else event.accepted = false
            } else if (shift && jump[event.key]) root.hub.setCategory(jump[event.key])
            else switch (event.key) {
                case Qt.Key_Up: root.move(0, -1); break
                case Qt.Key_Down: root.move(0, 1); break
                case Qt.Key_Left: root.move(-1, 0); break
                case Qt.Key_Right: root.move(1, 0); break
                case Qt.Key_A: root.panel = "categories"; break
                case Qt.Key_D: root.panel = "content"; break
                case Qt.Key_Q: root.showSidebar = !root.showSidebar; break
                case Qt.Key_E: root.showDetails = !root.showDetails; break
                case Qt.Key_T: root.gridView = !root.gridView; break
                case Qt.Key_F: root.hub.toggleStar(); break
                case Qt.Key_G: root.hub.openFolder(); break
                case Qt.Key_F5: root.hub.refreshBoard(); break
                case Qt.Key_Slash: search.forceActiveFocus(); break
                case Qt.Key_1: root.hub.toggleScope("personal"); break
                case Qt.Key_2: root.hub.toggleScope("client"); break
                case Qt.Key_4: root.hub.toggleStatus("active"); break
                case Qt.Key_5: root.hub.toggleStatus("sandbox"); break
                case Qt.Key_6: root.hub.toggleStatus("archived"); break
                case Qt.Key_F11: root.visibility = root.visibility === Window.FullScreen
                                 ? Window.Maximized : Window.FullScreen; break
                default: event.accepted = false
            }
        }
    }

    header: Rectangle {
        height: 72
        color: root.raised
        RowLayout {
            anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
            spacing: 16
            Image {
                source: root.logo
                sourceSize.height: 80
                Layout.preferredHeight: 40
                Layout.preferredWidth: 60
                fillMode: Image.PreserveAspectFit
                mipmap: true
            }
            Text { text: "FASTRACK"; color: root.fg; font { pixelSize: 30; bold: true; family: "Segoe UI" } }
            Text { text: "QML prototype \u00b7 " + root.hub.version; color: root.muted; font.pixelSize: 13 }
            Item { Layout.fillWidth: true }
            TextField {
                id: search
                Layout.preferredWidth: 220
                placeholderText: "Search projects  ( / )"
                placeholderTextColor: "#8b949e"
                color: root.fg
                font.pixelSize: 13
                background: Rectangle { color: root.bg; radius: 5; border.color: search.activeFocus ? root.accent : root.line }
                onTextEdited: root.hub.setSearch(text)
                Keys.onEscapePressed: { clear(); root.hub.setSearch(""); keys.forceActiveFocus() }
                Keys.onReturnPressed: { root.panel = "content"; keys.forceActiveFocus() }
            }
        }
    }

    footer: Rectangle {
        height: 28
        color: root.raised
        Text {
            anchors { left: parent.left; leftMargin: 20; verticalCenter: parent.verticalCenter }
            text: root.hub.status || "Arrows: move  \u00b7  A / D: categories / projects  \u00b7  T: list or grid  \u00b7  F: star  \u00b7  G: open folder  \u00b7  Q / E: fold panels"
            color: root.muted
            font.pixelSize: 12
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ---------------------------------------------------- sidebar
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: root.showSidebar ? 300 : 0
            Behavior on Layout.preferredWidth { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            clip: true
            color: root.bg

            Flickable {
                width: 300
                height: parent.height
                contentHeight: side.height + 32
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}

                Column {
                    id: side
                    x: 16; y: 16
                    width: 268
                    spacing: 8

                    Repeater {
                        model: root.hub.sidebar
                        Column {
                            id: section
                            required property var modelData
                            width: side.width
                            spacing: 6
                            Text { text: section.modelData.title.toUpperCase(); color: root.muted; font { pixelSize: 11; bold: true } }
                            Flow {
                                width: parent.width
                                spacing: 6
                                Repeater {
                                    model: section.modelData.items
                                    Rectangle {
                                        id: tile
                                        required property var modelData
                                        readonly property bool on: root.hub.category === modelData.key
                                        width: modelData.banner ? side.width : (side.width - 6) / 2
                                        height: 44
                                        radius: 5
                                        color: on ? modelData.color : tileArea.containsMouse ? root.hover : root.raised
                                        border.width: on && root.panel === "categories" ? 2 : 0
                                        border.color: "white"
                                        Row {
                                            anchors { left: parent.left; leftMargin: 9; verticalCenter: parent.verticalCenter }
                                            spacing: 6
                                            Text { text: tile.modelData.icon; font.pixelSize: 17; color: tile.on ? "white" : tile.modelData.color }
                                            Text {
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: tile.modelData.name
                                                width: Math.min(implicitWidth, tile.width - 42)
                                                elide: Text.ElideRight
                                                color: root.fg
                                                font { pixelSize: 13; bold: tile.on }
                                            }
                                        }
                                        MouseArea {
                                            id: tileArea
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: { root.panel = "categories"; root.hub.setCategory(tile.modelData.key) }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Text { text: "TOOLS"; visible: root.hub.tools.length > 0; topPadding: 8; color: root.muted; font { pixelSize: 11; bold: true } }
                    Repeater {
                        model: root.hub.tools
                        Column {
                            id: group
                            required property var modelData
                            width: side.width
                            Text { visible: text !== ""; text: group.modelData.title; color: root.muted; font.pixelSize: 12; bottomPadding: 4 }
                            Repeater {
                                model: group.modelData.tools
                                Rectangle {
                                    id: tool
                                    required property var modelData
                                    width: side.width; height: 36; radius: 5
                                    color: toolArea.containsMouse ? root.hover : "transparent"
                                    Text { x: 8; anchors.verticalCenter: parent.verticalCenter; text: tool.modelData.icon; color: root.fg; font.pixelSize: 15 }
                                    Text {
                                        anchors { left: parent.left; leftMargin: 38; right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                                        text: tool.modelData.name; color: root.fg; font.pixelSize: 13; elide: Text.ElideRight
                                    }
                                    MouseArea {
                                        id: toolArea
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onEntered: root.hub.say(tool.modelData.hint)
                                        onExited: root.hub.say("")
                                        onClicked: root.hub.runTool(tool.modelData.name)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: root.line }

        // ---------------------------------------------------- content
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Overview board
            RowLayout {
                anchors { fill: parent; margins: 20 }
                spacing: 20
                visible: root.hub.view === "overview"

                Column {
                    Layout.preferredWidth: 180
                    Layout.alignment: Qt.AlignTop
                    spacing: 4
                    Repeater {
                        model: root.hub.boardFilters
                        Rectangle {
                            id: filter
                            required property var modelData
                            readonly property bool on: root.hub.boardFilter === modelData.key
                            width: 180; height: 38; radius: 5
                            color: on ? root.picked : filterArea.containsMouse ? root.hover : root.raised
                            Rectangle { x: 12; anchors.verticalCenter: parent.verticalCenter; width: 9; height: 9; radius: 5; color: filter.modelData.color }
                            Text { x: 32; anchors.verticalCenter: parent.verticalCenter; text: filter.modelData.name; color: filter.modelData.count ? root.fg : root.muted; font { pixelSize: 13; bold: filter.on } }
                            Text { anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } text: filter.modelData.count; color: root.muted; font.pixelSize: 12 }
                            MouseArea { id: filterArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.hub.setBoardFilter(filter.modelData.key) }
                        }
                    }
                }

                ColumnLayout {
                    spacing: 12
                    Text { text: "What you are working on"; color: root.fg; font { pixelSize: 22; bold: true } }
                    ListView {
                        id: boardList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        model: root.hub.board
                        clip: true
                        spacing: 3
                        reuseItems: true
                        currentIndex: -1
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        Text { visible: boardList.count === 0; text: "Nothing on the board here"; color: root.muted; font.pixelSize: 14 }
                        delegate: Rectangle {
                            id: row
                            required property int index
                            required property string pid
                            required property string name
                            required property string sub
                            required property string step
                            required property color stepColor
                            required property bool starred
                            width: ListView.view.width; height: 58; radius: 5
                            color: ListView.isCurrentItem ? root.picked : rowArea.containsMouse ? root.hover : root.raised
                            Rectangle { width: 3; height: parent.height; radius: 2; color: root.accent; visible: row.ListView.isCurrentItem }
                            Column {
                                anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                                width: parent.width * 0.58 - 14
                                spacing: 2
                                Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: (row.starred ? "\u2605 " : "") + row.name; color: root.fg; font { pixelSize: 14; weight: Font.DemiBold } }
                                Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.sub; color: root.muted; font.pixelSize: 12 }
                            }
                            Text {
                                x: parent.width * 0.6; width: parent.width * 0.4 - 12
                                anchors.verticalCenter: parent.verticalCenter
                                elide: Text.ElideRight; textFormat: Text.PlainText
                                text: row.step ? "\u25cf  " + row.step : ""; color: row.stepColor; font.pixelSize: 13
                            }
                            MouseArea {
                                id: rowArea
                                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { root.panel = "content"; root.hub.select(row.pid) }
                                onDoubleClicked: root.hub.openFolder()
                            }
                        }
                    }
                }
            }

            // Projects of one category
            ColumnLayout {
                anchors { fill: parent; margins: 20 }
                spacing: 12
                visible: root.hub.view === "projects"

                RowLayout {
                    spacing: 8
                    Text { text: root.hub.categoryName; color: root.fg; font { pixelSize: 22; bold: true } }
                    Text { text: root.hub.projectCount + (root.hub.projectCount === 1 ? " project" : " projects"); color: root.muted; font.pixelSize: 13; Layout.fillWidth: true; elide: Text.ElideRight }
                    Slider { visible: root.gridView; from: 120; to: 270; value: root.cardSize; onMoved: root.cardSize = value; Layout.preferredWidth: 110; focusPolicy: Qt.NoFocus }
                    FlatButton { text: root.gridView ? "List" : "Grid"; onClicked: root.gridView = !root.gridView }
                }
                Row {
                    spacing: 6
                    Repeater {
                        model: ["personal", "client"]
                        FlatButton { required property string modelData; text: modelData; on: root.hub.scopes.includes(modelData); onClicked: root.hub.toggleScope(modelData) }
                    }
                    Item { width: 12; height: 1 }
                    Repeater {
                        model: ["active", "sandbox", "archived"]
                        FlatButton { required property string modelData; text: modelData; on: root.hub.statuses.includes(modelData); onClicked: root.hub.toggleStatus(modelData) }
                    }
                }
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Text { visible: root.hub.projectCount === 0; anchors.horizontalCenter: parent.horizontalCenter; y: 20; text: "No projects found"; color: root.muted; font.pixelSize: 14 }

                    GridView {
                        id: grid
                        readonly property int columns: Math.max(1, Math.floor(width / cellWidth))
                        anchors.fill: parent
                        visible: root.gridView
                        model: root.gridView ? root.hub.projects : null
                        onModelChanged: root.syncSelection()
                        cellWidth: root.cardSize + 12; cellHeight: root.cardSize + 12
                        clip: true
                        reuseItems: true
                        currentIndex: -1
                        highlightFollowsCurrentItem: false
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
                            required property bool archived
                            required property bool sandbox
                            required property bool starred
                            width: root.cardSize; height: root.cardSize
                            readonly property real unit: width / 120
                            readonly property color bar: archived ? Qt.darker(tint, 2.6) : tint

                            Rectangle {
                                anchors.fill: parent
                                color: cell.GridView.isCurrentItem ? root.picked : cardArea.containsMouse ? root.hover : "#1c2128"
                                border.width: cell.GridView.isCurrentItem ? 2 : 0
                                border.color: root.accent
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
                                color: cell.archived ? "#ff9a94" : "#e3b341"; font.pixelSize: 9 * cell.unit
                            }
                            Text {
                                y: 24 * cell.unit; x: 6; width: parent.width - 12
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; textFormat: Text.PlainText
                                text: cell.name; color: "white"; font { pixelSize: 11 * cell.unit; bold: true }
                            }
                            Column {
                                anchors { bottom: parent.bottom; bottomMargin: 7 * cell.unit; left: parent.left; right: parent.right; margins: 6 }
                                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: cell.sub; color: root.muted; font.pixelSize: 9.5 * cell.unit }
                                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: cell.date; color: root.muted; font.pixelSize: 9.5 * cell.unit }
                            }
                            MouseArea {
                                id: cardArea
                                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { root.panel = "content"; root.hub.select(cell.pid) }
                                onDoubleClicked: root.hub.openFolder()
                            }
                        }
                    }

                    ListView {
                        id: list
                        anchors.fill: parent
                        visible: !root.gridView
                        model: root.gridView ? null : root.hub.projects
                        onModelChanged: root.syncSelection()
                        clip: true
                        reuseItems: true
                        currentIndex: -1
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Rectangle {
                            id: entry
                            required property int index
                            required property string pid
                            required property string name
                            required property string client
                            required property string date
                            required property color tint
                            required property bool archived
                            required property bool starred
                            width: ListView.view.width; height: 32
                            color: ListView.isCurrentItem ? root.picked : entryArea.containsMouse ? root.hover : index % 2 ? root.raised : root.bg
                            Rectangle { width: 3; height: parent.height; color: entry.tint }
                            Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: entry.date; color: root.muted; font.pixelSize: 13 }
                            Text { x: 110; width: parent.width * 0.3 - 10; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: entry.client; color: root.muted; font.pixelSize: 13 }
                            Text { x: 110 + parent.width * 0.3; width: parent.width - x - 10; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: (entry.starred ? "\u2605 " : "") + entry.name; color: entry.archived ? root.muted : root.fg; font.pixelSize: 13 }
                            MouseArea {
                                id: entryArea
                                anchors.fill: parent; hoverEnabled: true
                                onClicked: { root.panel = "content"; root.hub.select(entry.pid) }
                                onDoubleClicked: root.hub.openFolder()
                            }
                        }
                    }
                }
            }

            Text {
                visible: root.hub.view === "other"
                anchors.centerIn: parent
                text: root.hub.categoryName + " isn't part of this prototype"
                color: root.muted
                font.pixelSize: 16
            }
        }

        // ---------------------------------------------------- selected project
        Rectangle {
            Layout.fillHeight: true
            readonly property bool open: root.showDetails && root.hub.view !== "other"
            Layout.preferredWidth: open ? 320 : 0
            Behavior on Layout.preferredWidth { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            clip: true
            color: root.raised

            Flickable {
                width: 320; height: parent.height
                contentHeight: info.height + 40
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                Column {
                    id: info
                    readonly property var project: root.hub.details
                    x: 20; y: 20; width: 280
                    spacing: 12
                    Text { text: "SELECTED PROJECT"; color: root.muted; font { pixelSize: 11; bold: true } }
                    Text { visible: !info.project.pid; text: "No project selected"; color: root.muted; font.pixelSize: 13 }
                    Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: info.project.name || ""; color: root.fg; font { pixelSize: 18; bold: true } }
                    Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: root.muted; font.pixelSize: 13
                           text: [info.project.client, info.project.category, info.project.date, info.project.status].filter(x => x).join(" \u00b7 ") }
                    Row {
                        visible: !!info.project.pid
                        spacing: 8
                        FlatButton { text: "Open folder"; base: "#20743b"; onClicked: root.hub.openFolder() }
                        FlatButton { text: info.project.starred ? "\u2605 Starred" : "\u2606 Star"; onClicked: root.hub.toggleStar() }
                    }
                    Text { visible: steps.count > 0; topPadding: 6; text: "PROGRESS   " + info.project.done + " / " + info.project.required; color: root.muted; font { pixelSize: 11; bold: true } }
                    Rectangle {
                        visible: steps.count > 0
                        width: parent.width; height: 4; radius: 2; color: root.line
                        Rectangle {
                            height: 4; radius: 2; color: "#3fb950"
                            width: parent.width * (info.project.required ? info.project.done / info.project.required : 0)
                            Behavior on width { NumberAnimation { duration: 160 } }
                        }
                    }
                    Repeater {
                        id: steps
                        model: info.project.steps || []
                        Item {
                            id: step
                            required property var modelData
                            width: info.width; height: stepText.height
                            Text { text: step.modelData.mark; color: step.modelData.color; font.pixelSize: 13 }
                            Column {
                                id: stepText
                                x: 22; width: parent.width - 22
                                Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: step.modelData.name; color: step.modelData.next ? root.fg : root.muted; font { pixelSize: 13; bold: step.modelData.next } }
                                Text { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: step.modelData.note; color: root.muted; font.pixelSize: 12 }
                            }
                        }
                    }
                    Text { visible: !!info.project.folder; topPadding: 6; text: "FOLDER"; color: root.muted; font { pixelSize: 11; bold: true } }
                    Text { width: parent.width; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; text: info.project.folder || ""; color: root.muted; font.pixelSize: 12 }
                }
            }
        }
    }
}
