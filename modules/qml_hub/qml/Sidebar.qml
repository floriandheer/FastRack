import QtQuick
import QtQuick.Controls

// Categories, operations, notes/folder buttons and tools.
Flickable {
    id: bar
    required property var hub
    required property string panel
    required property int tool
    signal entered(string name)
    signal toolPicked(int index)
    contentHeight: side.height + 32
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}
    onToolChanged: if (panel === "tools" && tools.itemAt(tool)) {
        const top = tools.itemAt(tool).mapToItem(contentItem, 0, 0).y
        contentY = Math.max(0, Math.min(contentHeight - height, Math.max(top - height + 60, Math.min(contentY, top - 20))))
    }

    Rectangle { width: 3; height: tools.count ? toolsTitle.y + 12 : side.height; color: Theme.accent; visible: bar.panel === "categories" }
    Rectangle { width: 3; y: toolsTitle.y + 20; height: side.height - toolsTitle.y; color: Theme.accent; visible: bar.panel === "tools" }

    Column {
        id: side
        x: 16; y: 16
        width: 268
        spacing: 8
        Repeater {
            model: bar.hub.sidebar
            Column {
                id: section
                required property var modelData
                width: side.width
                spacing: 6
                Heading { text: section.modelData.title.toUpperCase(); topPadding: 0 }
                Flow {
                    width: parent.width
                    spacing: 6
                    Repeater {
                        model: section.modelData.items
                        Rectangle {
                            id: tile
                            required property var modelData
                            readonly property bool on: bar.hub.selected.includes(modelData.key)
                            width: modelData.banner ? side.width : (side.width - 6) / 2
                            height: 44; radius: 5
                            color: on ? modelData.color : tileArea.containsMouse ? Theme.hover : Theme.raised
                            border { width: on && bar.panel === "categories" && bar.hub.primaryKey === modelData.key ? 2 : 0; color: "white" }
                            Row {
                                anchors { left: parent.left; leftMargin: 9; verticalCenter: parent.verticalCenter }
                                spacing: 6
                                Text { text: tile.modelData.icon; font.pixelSize: 17; color: tile.on ? "white" : tile.modelData.color }
                                Text { anchors.verticalCenter: parent.verticalCenter; text: tile.modelData.name; width: Math.min(implicitWidth, tile.width - 38); font.letterSpacing: tile.on ? -0.2 : 0; elide: Text.ElideRight; color: Theme.fg; font.pixelSize: 13; font.bold: tile.on }
                            }
                            MouseArea {
                                id: tileArea
                                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: m => {
                                    bar.entered("categories")
                                    bar.hub.select(tile.modelData.key, m.button === Qt.LeftButton && !!(m.modifiers & Qt.ShiftModifier))
                                    if (m.button === Qt.RightButton && bar.hub.hasSettings) bar.hub.openSettings(tile.modelData.key)
                                }
                            }
                        }
                    }
                }
            }
        }
        Row {
            spacing: 6
            FlatButton { visible: bar.hub.folderLabel !== ""; width: side.width - 76 - (gear.visible ? 38 : 0); alignLeft: true; text: "\ud83d\udcc1  " + bar.hub.folderLabel; hint: "Open this folder (G)"; onHinted: t => bar.hub.set_hint(t); onClicked: bar.hub.openCategoryFolder() }
            FlatButton { width: 70; text: "Notes"; hint: "Open this category's notes (N)"; onHinted: t => bar.hub.set_hint(t); onClicked: bar.hub.openNotes() }
            FlatButton { id: gear; visible: bar.hub.hasSettings; width: 32; text: "\u2699"; hint: "This category's settings"; onHinted: t => bar.hub.set_hint(t); onClicked: bar.hub.openSettings(bar.hub.primaryKey) }
        }
        Heading { id: toolsTitle; text: "TOOLS"; visible: tools.count > 0; topPadding: 8 }
        Repeater {
            id: tools
            model: bar.hub.tools
            Column {
                id: entry
                required property var modelData
                required property int index
                readonly property bool here: bar.panel === "tools" && bar.tool === index
                width: side.width
                Text { visible: text !== ""; text: entry.modelData.header; color: Theme.muted; font.pixelSize: 12; topPadding: 6; bottomPadding: 4 }
                Rectangle {
                    width: side.width; height: 38; radius: 5
                    color: entry.here || toolArea.containsMouse ? Theme.hover : "transparent"
                    border { width: entry.here ? 2 : 0; color: Theme.accent }
                    Text { x: 8; anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.icon; color: Theme.fg; font.pixelSize: 15 }
                    Text { x: 38; width: parent.width - 44 - (entry.modelData.gear ? 32 : 0) - (entry.modelData.mode ? 40 : 0); anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.name; color: Theme.fg; font.pixelSize: 13; elide: Text.ElideRight }
                    MouseArea {
                        id: toolArea
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: bar.hub.set_hint(entry.modelData.hint)
                        onExited: bar.hub.set_hint("")
                        onClicked: { bar.toolPicked(entry.index); bar.hub.runTool(entry.index, false) }
                    }
                    Rectangle {
                        id: sw
                        visible: entry.modelData.mode !== ""
                        anchors { right: parent.right; rightMargin: 34; verticalCenter: parent.verticalCenter }
                        width: 32; height: 32; radius: 4; color: Theme.card
                        border { width: 1; color: Theme.line }
                        SequentialAnimation { id: flash; PropertyAction { target: sw.border; property: "color"; value: Theme.error } PauseAnimation { duration: 350 } PropertyAction { target: sw.border; property: "color"; value: Theme.line } }
                        Repeater {
                            model: [["export", "out", "#3fb950"], ["import", "in", "#f85149"]]
                            Rectangle {
                                id: half
                                required property var modelData
                                required property int index
                                readonly property bool on: entry.modelData.mode === modelData[0]
                                x: 1; y: 1 + index * 15; width: 30; height: 15; radius: 3
                                color: on ? modelData[2] : "transparent"
                                Text { anchors.centerIn: parent; text: half.modelData[1]; color: half.on ? Theme.bg : entry.modelData.locked ? "#6e7681" : Theme.fg; font { pixelSize: 10; bold: half.on } }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: if (entry.modelData.locked) flash.restart(); else bar.hub.setMode(entry.index, half.modelData[0]) }
                            }
                        }
                    }
                    Text {
                        visible: entry.modelData.gear
                        anchors { right: parent.right; rightMargin: 9; verticalCenter: parent.verticalCenter }
                        text: "\u2699"; color: gearArea.containsMouse ? Theme.accent : Theme.muted; font.pixelSize: 16
                        MouseArea { id: gearArea; anchors { fill: parent; margins: -6 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onEntered: bar.hub.set_hint("Open this tool's window (Shift+Enter)"); onExited: bar.hub.set_hint("")
                                    onClicked: { bar.toolPicked(entry.index); bar.hub.runTool(entry.index, true) } }
                    }
                }
            }
        }
    }
}
