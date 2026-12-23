import QtQuick
import QtQuick.Controls

// Big category tiles, then a box with the tools and, at its bottom, the directory, notes and settings of the category.
Flickable {
    id: bar
    required property var hub
    required property string panel
    required property int tool
    signal entered(string name)
    signal toolPicked(int index)
    // On a low window the tools keep some room and the whole bar scrolls.
    readonly property real boxHeight: Math.max(pinned.height + 176, height - box.y - 16)
    contentHeight: box.y + boxHeight + 16
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { policy: bar.contentHeight > bar.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff; width: 8 }
    onToolChanged: if (panel === "tools") reveal()
    onHeightChanged: if (panel === "tools") reveal()
    onPanelChanged: if (panel === "tools") reveal(); else if (panel === "categories") contentY = 0
    function reveal() {
        contentY = Math.max(0, contentHeight - height)
        const row = tools.itemAt(tool)
        if (row) toolList.contentY = Math.max(0, Math.min(toolList.contentHeight - toolList.height, Math.max(row.y + row.height - toolList.height, Math.min(toolList.contentY, row.y))))
    }

    Rectangle { x: 8; y: side.y + 24; width: 3; height: side.height - 24; color: Theme.accent; visible: bar.panel === "categories" }

    Column {
        id: side
        x: 16; y: 16
        width: 268
        spacing: 22
        Repeater {
            model: bar.hub.sidebar
            Column {
                id: section
                required property var modelData
                visible: modelData.items.length > 0
                width: side.width
                spacing: 8
                Heading { text: section.modelData.title.toUpperCase(); topPadding: 0 }
                Flow {
                    width: parent.width
                    spacing: 8
                    Repeater {
                        model: section.modelData.items
                        Rectangle {
                            id: tile
                            required property var modelData
                            objectName: "tile_" + modelData.key
                            readonly property bool banner: modelData.banner
                            readonly property bool on: bar.hub.selected.includes(modelData.key)
                            width: banner ? side.width : (side.width - 8) / 2
                            height: banner ? 58 : 115
                            color: on ? modelData.color : tileArea.containsMouse ? Theme.hover : Theme.raised
                            // Which of several selected categories the tools' buttons below are for.
                            border { width: on && bar.hub.selected.length > 1 && bar.hub.primaryKey === modelData.key ? 2 : 0; color: "white" }
                            Grid {
                                anchors.centerIn: parent
                                columns: tile.banner ? 2 : 1
                                spacing: tile.banner ? 12 : 8
                                horizontalItemAlignment: Grid.AlignHCenter; verticalItemAlignment: Grid.AlignVCenter
                                Glyph { text: tile.modelData.icon; size: tile.banner ? 24 : 34; color: tile.on ? "white" : tile.modelData.color }
                                Text { text: tile.banner ? tile.modelData.name.toUpperCase() : tile.modelData.name; color: Theme.fg; font { pixelSize: tile.banner ? 16 : 14; bold: true } }
                            }
                            MouseArea {
                                id: tileArea
                                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onEntered: bar.hub.set_hint(tile.modelData.shortcut ? "Shortcut: " + tile.modelData.shortcut : "")
                                onExited: bar.hub.set_hint("")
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
    }

    // A strip like the sticky note it stands for.
    component Strip: Rectangle {
        id: strip
        property string icon
        property string text
        property string hint
        property color accent
        property color base
        property color over
        property color ink
        signal clicked()
        width: pinned.width; height: 42
        color: stripArea.containsMouse ? over : base
        Rectangle { width: 4; height: parent.height; color: strip.accent }
        Glyph { x: 14; anchors.verticalCenter: parent.verticalCenter; text: strip.icon; color: strip.ink; size: 17 }
        Text { x: 46; width: parent.width - 54; anchors.verticalCenter: parent.verticalCenter; text: strip.text; color: strip.ink; font.pixelSize: 13; elide: Text.ElideRight }
        MouseArea { id: stripArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: bar.hub.set_hint(strip.hint); onExited: bar.hub.set_hint(""); onClicked: strip.clicked() }
    }

    Rectangle {
        id: box
        x: 16; y: side.y + side.height + 22
        width: 268; height: bar.boxHeight
        color: Theme.raised
        border { width: 1; color: Theme.line }
        Rectangle { width: 3; height: parent.height; color: Theme.accent; visible: bar.panel === "tools" }
        Heading { id: toolsTitle; x: 12; y: 10; text: "TOOLS"; topPadding: 0 }
        Flickable {
            id: toolList
            anchors { left: parent.left; right: parent.right; top: toolsTitle.bottom; bottom: pinned.top; leftMargin: 8; rightMargin: 8; topMargin: 6; bottomMargin: 8 }
            contentHeight: toolRows.height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { width: 6 }
            Column {
                id: toolRows
                width: toolList.width
                Repeater {
                    id: tools
                    model: bar.hub.tools
                    Column {
                        id: entry
                        required property var modelData
                        required property int index
                        readonly property bool here: bar.panel === "tools" && bar.tool === index
                        width: toolList.width
                        Text { visible: text !== ""; text: entry.modelData.header; color: Theme.muted; font.pixelSize: 12; topPadding: 6; bottomPadding: 4 }
                        Rectangle {
                            width: toolList.width; height: 38; radius: 5
                            color: entry.here || toolArea.containsMouse ? Theme.hover : "transparent"
                            border { width: entry.here ? 2 : 0; color: Theme.accent }
                            Glyph { x: 8; anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.icon; color: entry.modelData.color; size: 16 }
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
        Column {
            id: pinned
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 10 }
            spacing: 4
            Strip { objectName: "folderStrip"; visible: bar.hub.folderLabel !== ""; icon: "\ud83d\udcc2"; text: bar.hub.folderLabel; hint: "Open this folder  \u00b7  G or 0"
                    base: "#E3F2FD"; over: "#C5D9E8"; accent: "#2196F3"; ink: "#1565C0"; onClicked: bar.hub.openCategoryFolder() }
            Strip { objectName: "notesStrip"; icon: "\ud83d\udcdd"; text: bar.hub.notesLabel; hint: "Open these notes  \u00b7  N or ."
                    base: "#FFF9C4"; over: "#E6E0B0"; accent: "#FFD54F"; ink: "#5D4037"; onClicked: bar.hub.openNotes() }
            Strip { objectName: "settingsStrip"; visible: bar.hub.hasSettings; icon: "\u2699"; text: bar.hub.notesLabel.replace(/Notes$/, "Settings"); hint: "This category's settings"
                    base: Theme.card; over: Theme.hover; accent: Theme.muted; ink: Theme.fg; onClicked: bar.hub.openSettings(bar.hub.primaryKey) }
        }
    }
}
