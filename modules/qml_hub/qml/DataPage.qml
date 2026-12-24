import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: page
    required property var hub
    readonly property var map: hub.dataMap
    readonly property var p: map.details
    property alias side: panel
    signal touched()
    spacing: 0
    function move(dx, dy) { map.step(dy || dx); show() }
    function activate() { if (map.selectedKey) map.editDataset(map.selectedKey) }
    function refresh() { map.rescan() }
    function show() { const i = list.model.findIndex(r => r.key === map.selectedKey); if (i >= 0) list.positionViewAtIndex(i, ListView.Contain) }
    function hint(t) { hub.set_hint(t) }
    onPChanged: panel.repair()

    ColumnLayout {
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 20
        spacing: 12
        RowLayout {
            spacing: 6
            Text { text: "Data Manager"; color: Theme.fg; font { pixelSize: 22; bold: true } }
            Places { hub: page.hub; compact: page.width < 1000 }
            Text { Layout.fillWidth: true; leftPadding: 8; elide: Text.ElideRight; text: "Where your data lives, and what moves it"; color: Theme.muted; font.pixelSize: 13 }
            FlatButton { text: "Rescan"; hint: page.map.scanHint; onHinted: t => page.hint(t); onClicked: page.map.rescan() }
            FlatButton { text: "Groups"; onClicked: page.map.editList("groups", "") }
            FlatButton { text: "Locations"; onClicked: page.map.editList("locations", "") }
            FlatButton { text: "Transports"; onClicked: page.map.editList("transports", "") }
            FlatButton { text: "+ Dataset"; base: Theme.green; onClicked: page.map.newDataset("") }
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
            readonly property int cols: page.map.locations.length
            readonly property real nameWidth: Math.max(330, width * 0.32)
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
                    model: page.map.locations
                    Rectangle {
                        id: head
                        required property var modelData
                        required property int index
                        x: list.nameWidth + index * list.cellWidth; width: list.cellWidth; height: 52
                        color: headArea.containsMouse ? Theme.hover : "transparent"
                        Column { anchors.centerIn: parent
                            Glyph { anchors.horizontalCenter: parent.horizontalCenter; text: head.modelData.icon; size: 15 }
                            Text { width: head.width - 6; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: head.modelData.name; color: Theme.fg; font.pixelSize: 12 } }
                        MouseArea { id: headArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onEntered: page.hint(head.modelData.hint); onExited: page.hint(""); onClicked: page.map.editList("locations", head.modelData.key) }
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
                    Text { anchors { left: groupName.right; leftMargin: 12; baseline: groupName.baseline } text: row.modelData.sub || ""; color: Theme.muted; font.pixelSize: 11 }
                    FlatButton { anchors { right: parent.right; rightMargin: 10 } y: 14; height: 26; text: "+"; hint: "Add a dataset to this group"; onHinted: t => page.hint(t); onClicked: page.map.newDataset(row.modelData.group) }
                    Text { visible: !!row.modelData.empty; x: 12; y: 50; text: "Nothing in this group yet"; color: Theme.muted; font.pixelSize: 12 }
                }
                Rectangle {
                    visible: !row.isGroup; anchors { fill: parent; bottomMargin: 1 }
                    color: row.on ? Theme.picked : nameArea.containsMouse ? Theme.hover : Theme.raised
                    Rectangle { width: 3; height: parent.height; color: Theme.accent; visible: row.on }
                    Glyph { x: 11; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.icon || ""; size: 16 }
                    Text { x: 42; width: list.nameWidth - 48 - chips.width; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.modelData.name || ""; color: Theme.fg; font { pixelSize: 14; bold: row.on } }
                    MouseArea { id: nameArea; width: list.nameWidth; height: parent.height; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { page.touched(); page.map.select(row.modelData.key) } onDoubleClicked: page.map.editDataset(row.modelData.key) }
                    Row {
                        id: chips
                        x: list.nameWidth - width - 6; anchors.verticalCenter: parent.verticalCenter; spacing: 3
                        Repeater { model: row.modelData.links || []
                            Rectangle { id: chip; required property var modelData; width: chipText.implicitWidth + 10; height: 20; radius: 4; color: "transparent"; border.color: chipArea.containsMouse ? Theme.accent : Theme.line
                                Text { id: chipText; anchors.centerIn: parent; text: chip.modelData.text; color: chipArea.containsMouse || chip.modelData.text === "Configure" ? Theme.accent : Theme.muted; font.pixelSize: 10 }
                                MouseArea { id: chipArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onEntered: page.hint(chip.modelData.hint); onExited: page.hint(""); onClicked: page.map.open(chip.modelData.path) } } }
                    }
                    Repeater {
                        model: row.modelData.cells || []
                        Rectangle {
                            id: cell
                            required property var modelData
                            required property int index
                            x: list.nameWidth + index * list.cellWidth; width: list.cellWidth; height: parent.height
                            color: cellArea.containsMouse ? Theme.hover : "transparent"
                            Column { anchors.centerIn: parent
                                Glyph { anchors.horizontalCenter: parent.horizontalCenter; text: cell.modelData.glyph || (cellArea.containsMouse ? "+" : "\u00b7"); color: cell.modelData.glyph ? Theme.ink(cell.modelData.color) : Theme.muted; size: 18 }
                                Text { visible: text !== ""; width: cell.width - 6; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; textFormat: Text.PlainText; text: cell.modelData.text; color: Theme.muted; font.pixelSize: 10 } }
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

    NavPanel {
        id: panel
        Layout.fillHeight: true
        open: !page.hub.tracker.detailsCollapsed
        Heading { text: "SELECTED DATASET"; topPadding: 0 }
        Text { visible: !page.p.key; text: "Select a dataset in the map"; color: Theme.muted; font.pixelSize: 13 }
        Column {
            visible: !!page.p.key
            width: parent.width; spacing: 8
            Row {
                spacing: 8
                Glyph { id: mark; anchors.verticalCenter: parent.verticalCenter; text: page.p.icon || ""; size: 18 }
                Text { width: 294 - (mark.text ? mark.width + 8 : 0); wrapMode: Text.Wrap; textFormat: Text.PlainText; text: page.p.name || ""; color: Theme.fg; font { pixelSize: 18; bold: true } }
            }
            Text { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: page.p.sub || ""; color: Theme.muted; font.pixelSize: 12 }
            Flow {
                width: parent.width; spacing: 6
                FlatButton { text: "Edit"; onClicked: page.map.editDataset(page.p.key) }
                FlatButton { visible: !!page.p.app; text: "Launch " + page.p.app; ink: Theme.accent; onClicked: page.map.launch() }
                Repeater { model: page.p.links || []
                    FlatButton { required property var modelData; text: modelData.text; hint: modelData.path; onHinted: t => page.hint(t); onClicked: page.map.open(modelData.path) } }
            }
            Heading { text: "TOOLS" }
            Text { visible: !(page.p.tools || []).length; text: "No tools linked. Add some with Edit."; color: Theme.muted; font.pixelSize: 12 }
            Repeater { model: page.p.tools || []
                Row { id: tool; required property var modelData; spacing: 4
                    FlatButton { width: 294 - (gear.visible ? 36 : 0); alignLeft: true; icon: tool.modelData.icon; text: tool.modelData.name; onClicked: page.map.runTool(tool.modelData.ref, false) }
                    FlatButton { id: gear; visible: tool.modelData.gear; width: 32; icon: "\ud83d\uddd7"; hint: "Open this tool's window"; onHinted: t => page.hint(t); onClicked: page.map.runTool(tool.modelData.ref, true) } } }
            Heading { text: "WHERE IT LIVES" }
            Text { visible: !(page.p.places || []).length; text: "Not mapped yet. Click a cell in its row."; color: Theme.muted; font.pixelSize: 12 }
            Repeater { model: page.p.places || []
                Column { id: place; required property var modelData; width: 294; spacing: 2
                    FlatButton { width: parent.width; alignLeft: true; icon: place.modelData.icon; text: place.modelData.name + "  \u00b7  " + place.modelData.role; ink: Theme.ink(place.modelData.color); onClicked: page.map.editPlace(page.p.key, place.modelData.key) }
                    PathRow { visible: !!place.modelData.path; label: ""; path: place.modelData.path; onClicked: page.map.open(path); onRightClicked: page.hub.copy(path) }
                    Text { visible: !!place.modelData.notes; x: 4; width: parent.width - 8; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: place.modelData.notes; color: Theme.muted; font.pixelSize: 12 } } }
            Column {
                readonly property var f: page.p.files || ({})
                id: files
                visible: f.text !== undefined
                width: parent.width; spacing: 5
                Heading { text: "PIPELINE FILES" }
                PathRow { visible: !!files.f.path; label: ""; path: files.f.path || ""; onClicked: page.map.open(path); onRightClicked: page.hub.copy(path) }
                Repeater { model: files.f.entries || []
                    Rectangle { id: file; required property var modelData; width: 294; height: 24; radius: 4; color: fileArea.containsMouse ? Theme.hover : "transparent"
                        Text { x: 4; width: parent.width - 70; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: file.modelData.text; color: Theme.fg; font.pixelSize: 12 }
                        Text { anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter } text: file.modelData.size; color: Theme.muted; font.pixelSize: 11 }
                        MouseArea { id: fileArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: page.map.open(file.modelData.path) } } }
                Text { visible: !!files.f.text; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: files.f.text || ""; color: Theme.muted; font.pixelSize: 12 }
                Row { spacing: 6
                    FlatButton { visible: !!files.f.create; text: "+ Create folder"; onClicked: page.map.createFolder() }
                    FlatButton { visible: !!files.f.add; text: "+ Files"; onClicked: page.map.addFiles(false) }
                    FlatButton { visible: !!files.f.add; text: "+ Folder"; onClicked: page.map.addFiles(true) } }
            }
            Heading { visible: (page.p.gaps || []).length > 0; text: "SETUP GAPS" }
            Repeater { model: page.p.gaps || []
                Text { required property string modelData; width: 294; wrapMode: Text.Wrap; text: "\u26a0  " + modelData; color: Theme.warning; font.pixelSize: 12 } }
            Heading { text: "NOTES" }
            Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: page.p.notes || "Nothing written down yet. Use Edit to note what you'd forget."; color: page.p.notes ? Theme.fg : Theme.muted; font.pixelSize: 13 }
        }
    }
}
