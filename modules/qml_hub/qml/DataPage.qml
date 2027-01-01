import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: page
    required property var hub
    readonly property var map: hub.dataMap
    property alias side: panel
    signal touched()
    spacing: 0
    function move(dx, dy) { map.step(dy || dx); show() }
    function activate() { if (map.selectedKey) map.editDataset(map.selectedKey) }
    function more(point) { if (point) panel.pointer = point; panel.openMore(!!point) }
    function refresh() { map.rescan() }
    function show() { const i = list.model.findIndex(r => r.key === map.selectedKey); if (i >= 0) list.positionViewAtIndex(i, ListView.Contain) }
    function hint(t) { hub.set_hint(t) }

    Item {          // as narrow as the panels leave it, so that these stay in the window
    id: main
    Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 100
    ColumnLayout {
        anchors { fill: parent; margins: 20 }
        spacing: 12
        RowLayout {
            spacing: 8
            PageTitle { objectName: "dataTitle"; text: "Data" }
            Places { hub: page.hub }
            Text { Layout.fillWidth: true; leftPadding: 8; elide: Text.ElideRight; text: "Where your data lives, and what moves it"; color: Theme.muted; font.pixelSize: 13 }
            FlatButton { visible: main.width >= 480; text: "Refresh"; hint: page.map.scanHint; onHinted: t => page.hint(t); onClicked: page.map.rescan() }
            // With little room: a click on a group, a location or a transport opens the same lists.
            FlatButton { visible: main.width >= 680; text: "Groups"; onClicked: page.map.editList("groups", "") }
            FlatButton { visible: main.width >= 680; text: "Locations"; onClicked: page.map.editList("locations", "") }
            FlatButton { visible: main.width >= 680; text: "Transports"; onClicked: page.map.editList("transports", "") }
            FlatButton { text: "+ Dataset"; onClicked: page.map.newDataset("") }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            Heading { text: "MOVED BY"; rightPadding: 6; topPadding: 8 }
            Repeater { model: page.map.transports
                FlatButton { required property var modelData; height: 26; icon: modelData.icon; text: modelData.text; hint: modelData.hint; onHinted: t => page.hint(t); onClicked: page.map.editList("transports", modelData.key) } }
        }
        ListView {
            id: list
            readonly property int all: page.map.locations.length
            readonly property int cols: width >= 220 + all * 32 ? all : 0      // else only the names: the panel says where it lives
            readonly property real nameWidth: Math.max(150, Math.min(Math.max(330, width * 0.32), width - 70 - cols * 48))
            readonly property real cellWidth: cols ? (width - nameWidth - 70) / cols : 0
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            model: page.map.rows
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            headerPositioning: ListView.OverlayHeader
            header: Rectangle {
                z: 2; width: list.width; height: 52; color: Theme.raised
                Text { x: 12; anchors.verticalCenter: parent.verticalCenter; text: "DATASET"; color: Theme.muted; font { pixelSize: 11; bold: true } }
                Repeater {
                    model: list.cols ? page.map.locations : []
                    Rectangle {
                        id: head
                        objectName: "location-" + modelData.key
                        required property var modelData
                        required property int index
                        x: list.nameWidth + index * list.cellWidth; width: list.cellWidth; height: 52
                        color: headArea.containsMouse ? Theme.hover : "transparent"
                        Column { anchors.centerIn: parent
                            Glyph { anchors.horizontalCenter: parent.horizontalCenter; text: head.modelData.icon; size: 15 }
                            Text { width: head.width - 6; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: head.modelData.name; color: Theme.fg; font.pixelSize: 12 } }
                        MouseArea { id: headArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onEntered: page.hint(head.modelData.hint); onExited: page.hint(""); 
                                    onClicked: {
                                        if (!head.modelData.nas) return page.map.editList("locations", head.modelData.key)
                                        nasMenu.location = head.modelData.key
                                        nasMenu.rows = page.map.nasMenu()
                                        const p = head.mapToItem(main, 0, head.height)
                                        nasMenu.openAt(p.x, p.y)
                                    } }
                    }
                }
                Text { anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } text: "SETUP"; color: Theme.muted; font { pixelSize: 11; bold: true } }
            }
            delegate: Item {
                id: row
                required property var modelData
                readonly property bool isGroup: modelData.group !== undefined
                readonly property bool on: !isGroup && page.map.selectedKey === modelData.key
                width: list.width; height: isGroup ? (modelData.empty ? 78 : 48) : 50
                Item {
                    visible: row.isGroup; anchors.fill: parent
                    Glyph { id: groupMark; x: 6; anchors.verticalCenter: groupName.verticalCenter; text: row.modelData.groupIcon || ""; size: 13 }
                    Text { id: groupName; x: groupMark.text ? 29 : 6; y: 20; text: row.modelData.name || ""; color: Theme.fg; font { pixelSize: 12; bold: true }
                           MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.map.editList("groups", row.modelData.group) } }
                    Text { anchors { left: groupName.right; leftMargin: 12; right: parent.right; rightMargin: 48; baseline: groupName.baseline } elide: Text.ElideRight; text: row.modelData.sub || ""; color: Theme.muted; font.pixelSize: 11 }
                    FlatButton { anchors { right: parent.right; rightMargin: 10 } y: 14; height: 26; text: "+"; hint: "Add a dataset to this group"; onHinted: t => page.hint(t); onClicked: page.map.newDataset(row.modelData.group) }
                    Text { visible: !!row.modelData.empty; x: 12; y: 50; text: "Nothing in this group yet"; color: Theme.muted; font.pixelSize: 12 }
                }
                Rectangle {
                    visible: !row.isGroup; anchors { fill: parent; bottomMargin: 1 }
                    color: row.on ? Theme.picked : nameArea.containsMouse ? Theme.hover : Theme.raised
                    Rectangle { width: 3; height: parent.height; color: Theme.accent; visible: row.on }
                    Glyph { x: 11; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.icon || ""; size: 16 }
                    Text { x: 42; width: list.nameWidth - 48 - chips.width; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.modelData.name || ""; color: Theme.fg; font { pixelSize: 13; bold: row.on } }
                    MouseArea { id: nameArea; width: list.nameWidth; height: parent.height; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: m => { page.touched(); page.map.select(row.modelData.key); if (m.button === Qt.RightButton) page.more(mapToItem(null, m.x, m.y)) }
                                onDoubleClicked: m => { if (m.button === Qt.LeftButton) page.map.editDataset(row.modelData.key) } }
                    Row {
                        id: chips
                        x: list.nameWidth - width - 6; anchors.verticalCenter: parent.verticalCenter; spacing: 3
                        Repeater { model: row.modelData.links || []
                            Rectangle { id: chip; required property var modelData; width: chipText.implicitWidth + 10; height: 20; radius: 4; color: "transparent"; border.color: chipArea.containsMouse ? Theme.accent : Theme.line
                                Text { id: chipText; anchors.centerIn: parent; text: chip.modelData.text; color: chipArea.containsMouse || chip.modelData.text === "Configure" ? Theme.accent : Theme.muted; font.pixelSize: 11 }
                                MouseArea { id: chipArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onEntered: page.hint(chip.modelData.hint); onExited: page.hint(""); onClicked: page.map.open(chip.modelData.path) } } }
                    }
                    Repeater {
                        model: list.cols && row.modelData.cells || []
                        Rectangle {
                            id: cell
                            required property var modelData
                            required property int index
                            x: list.nameWidth + index * list.cellWidth; width: list.cellWidth; height: parent.height
                            color: cellArea.containsMouse ? Theme.hover : "transparent"
                            Column { anchors.centerIn: parent
                                Glyph { anchors.horizontalCenter: parent.horizontalCenter; text: cell.modelData.glyph || (cellArea.containsMouse ? "+" : "\u00b7"); color: cell.modelData.glyph ? Theme.ink(cell.modelData.color) : Theme.muted; size: 18 }
                                Text { visible: text !== ""; width: cell.width - 6; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; textFormat: Text.PlainText; text: cell.modelData.text; color: Theme.muted; font.pixelSize: 11 } }
                            MouseArea { id: cellArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onEntered: page.hint(cell.modelData.hint); onExited: page.hint(""); onClicked: page.map.editPlace(row.modelData.key, cell.modelData.location) }
                        }
                    }
                    Text { anchors { right: parent.right; rightMargin: 20; verticalCenter: parent.verticalCenter } text: row.modelData.gaps ? "\u26a0 " + row.modelData.gaps : "\u2713"; color: row.modelData.gaps ? Theme.warning : Theme.good; font.pixelSize: 13
                           MouseArea { anchors { fill: parent; margins: -8 } hoverEnabled: true; onEntered: page.hint(row.modelData.gapText); onExited: page.hint(""); onClicked: page.map.select(row.modelData.key) } }
                }
            }
        }
        Flow {
            Layout.fillWidth: true; spacing: 16
            Repeater { model: page.map.legend
                Row { id: role; required property var modelData; spacing: 4
                      Glyph { text: role.modelData.glyph; color: Theme.ink(role.modelData.color); size: 12 }
                      Text { text: role.modelData.label; color: Theme.muted; font.pixelSize: 12 }
                      HoverHandler { onHoveredChanged: page.hint(hovered ? role.modelData.hint : "") } } }
        }
    }
    MoreMenu {          // a click on the NAS, in the heading of the list
        id: nasMenu
        property string location: ""
        objectName: "nasMenu"
        onHinted: t => page.hint(t)
        onClosedAgain: page.touched()
        onChosen: command => command === "locations" ? page.map.editList("locations", location) : page.map.openNas(command)
    }
    }

    DataPanel { id: panel; Layout.fillHeight: true; hub: page.hub; onKeysFree: page.touched() }
}
