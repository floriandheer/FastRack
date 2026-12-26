import QtQuick
import QtQuick.Controls

// Where you can go: the Overview and the Sandbox, the categories, and under them the tools of the one you are in. That part scrolls when
// the window is low. Business and the Data Manager stay at the bottom (Dock.qml).
Item {
    id: all
    required property var hub
    required property string panel
    required property int tool                  // in the tools and the list at the bottom, as one list
    signal entered(string name)
    signal toolPicked(int index)

    Flickable {
        id: bar
        readonly property var hub: all.hub
        readonly property string panel: all.panel
        readonly property int tool: all.tool
        readonly property bool inTools: panel === "tools" && tool < hub.tools.length
        width: parent.width; height: parent.height - (dock.visible ? dock.height + 28 : 0)
        clip: true
        contentHeight: (box.visible ? box.y + box.height : side.y + side.height) + 6
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: bar.contentHeight > bar.height + 1 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff; width: 8 }
        onToolChanged: if (inTools) reveal()
        onHeightChanged: if (inTools) reveal()
        onPanelChanged: if (inTools) reveal();
        function show(top, height, above) { contentY = Math.max(0, Math.min(contentHeight - bar.height, Math.max(top + height + 16 - bar.height, Math.min(contentY, top - above)))) }
        function reveal() {
            const row = tools.itemAt(tool)
            if (!row) return
            show(box.y + toolRows.y + row.y, row.height, 40)
        }

        Rectangle { x: 6; y: side.y; width: 3; height: side.height; radius: 1.5; color: Theme.accent; visible: bar.panel === "categories" }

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
                    Heading { visible: !!text; text: section.modelData.title.toUpperCase(); topPadding: 0 }
                    SwitchBar {     // Overview and Sandbox: one switch, as Business and the Data Manager at the bottom
                        id: first
                        visible: section.modelData.key === "top"
                        width: parent.width; low: dock.low
                        tiles: visible ? section.modelData.items : []
                        chosen: bar.hub.primaryKey
                        readonly property bool here: visible && bar.panel === "categories" && tiles.some(t => t.key === chosen)
                        onHereChanged: if (here) bar.contentY = 0
                        onHinted: tile => bar.hub.set_hint(tile && tile.shortcut ? "Shortcut: " + tile.shortcut : "")
                        onPressed: (key, right) => { all.entered("categories"); bar.hub.select(key, false); if (right && bar.hub.hasSettings) bar.hub.openSettings(key) }
                    }
                    Flow {
                        visible: section.modelData.key !== "top"
                        width: parent.width
                        spacing: 8
                        Repeater {
                            model: section.modelData.key === "top" ? [] : section.modelData.items
                            Rectangle {
                                id: tile
                                required property var modelData
                                objectName: "tile_" + modelData.key
                                readonly property bool banner: modelData.banner
                                readonly property bool on: bar.hub.selected.includes(modelData.key)
                                readonly property bool here: on && bar.panel === "categories"
                                onHereChanged: if (here) bar.show(mapToItem(bar.contentItem, 0, 0).y, height, 50)
                                width: banner ? side.width : (side.width - 8) / 2
                                height: 58; radius: 8
                                color: on ? modelData.color : tileArea.containsMouse ? Theme.hover : Theme.raised
                                // Which of several selected categories the tools' buttons below are for.
                                border { width: on && bar.hub.selected.length > 1 && bar.hub.primaryKey === modelData.key ? 2 : 0; color: Theme.strong }
                                Row {
                                    anchors.centerIn: parent
                                    spacing: tile.banner ? 12 : 7
                                    Glyph { id: mark; anchors.verticalCenter: parent.verticalCenter; text: tile.modelData.icon; size: tile.banner ? 24 : 20; color: tile.on ? Theme.light ? Theme.on(tile.modelData.color) : Theme.onColor : Theme.tint(tile.modelData.color) }
                                    Text { anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, tile.width - mark.width - parent.spacing - 6); elide: Text.ElideRight
                                           text: tile.banner ? tile.modelData.name.toUpperCase() : tile.modelData.name; color: tile.on ? Theme.on(tile.modelData.color) : Theme.fg; font { pixelSize: tile.banner ? 16 : 13; bold: true } }
                                }
                                MouseArea {
                                    id: tileArea
                                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onEntered: bar.hub.set_hint(tile.modelData.shortcut ? "Shortcut: " + tile.modelData.shortcut : "")
                                    onExited: bar.hub.set_hint("")
                                    onClicked: m => {
                                        all.entered("categories")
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

        Rectangle {
            id: box
            objectName: "tools"
            visible: bar.hub.tools.length > 0
            x: 16; y: side.y + side.height + 22
            width: 268; height: toolRows.y + toolRows.height + 8
            radius: 8
            color: Theme.raised
            border { width: 1; color: Theme.line }
            Rectangle { x: -10; width: 3; height: parent.height; radius: 1.5; color: Theme.accent; visible: bar.inTools }
            Heading { x: 12; y: 10; text: bar.hub.toolsTitle; topPadding: 0 }
            Column {
                id: toolRows
                x: 8; y: 32; width: parent.width - 16
                Repeater {
                    id: tools
                    model: bar.hub.tools
                    Column {
                        id: entry
                        required property var modelData
                        required property int index
                        readonly property bool here: bar.panel === "tools" && bar.tool === index
                        width: toolRows.width
                        Text { visible: text !== ""; text: entry.modelData.header; color: Theme.muted; font.pixelSize: 12; topPadding: 6; bottomPadding: 4 }
                        Rectangle {
                            width: toolRows.width; height: dock.low ? 34 : 38; radius: 5
                            color: entry.here || toolArea.containsMouse ? Theme.hover : "transparent"
                            border { width: entry.here ? 2 : 0; color: Theme.accent }
                            Glyph { x: 8; anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.icon; color: Theme.tint(entry.modelData.color); size: 16 }
                            Text { x: 38; width: parent.width - 44 - (entry.modelData.gear ? 32 : 0) - (entry.modelData.mode ? 40 : 0); anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.name; color: Theme.fg; font.pixelSize: 13; elide: Text.ElideRight }
                            MouseArea {
                                id: toolArea
                                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onEntered: bar.hub.set_hint(entry.modelData.hint)
                                onExited: bar.hub.set_hint("")
                                onClicked: { all.toolPicked(entry.index); bar.hub.runTool(entry.index, false) }
                            }
                            Rectangle {
                                id: sw
                                visible: entry.modelData.mode !== ""
                                anchors { right: parent.right; rightMargin: 34; verticalCenter: parent.verticalCenter }
                                width: 32; height: 32; radius: 4; color: Theme.card
                                border { width: 1; color: Theme.line }
                                SequentialAnimation { id: flash; PropertyAction { target: sw.border; property: "color"; value: Theme.error } PauseAnimation { duration: 350 } PropertyAction { target: sw.border; property: "color"; value: Theme.line } }
                                Repeater {
                                    model: [["export", "out", Theme.good], ["import", "in", Theme.error]]
                                    Rectangle {
                                        id: half
                                        required property var modelData
                                        required property int index
                                        readonly property bool on: entry.modelData.mode === modelData[0]
                                        x: 1; y: 1 + index * 15; width: 30; height: 15; radius: 3
                                        color: on ? modelData[2] : "transparent"
                                        Text { anchors.centerIn: parent; text: half.modelData[1]; color: half.on ? Theme.bg : entry.modelData.locked ? Theme.off : Theme.fg; font { pixelSize: 11; bold: half.on } }
                                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: if (entry.modelData.locked) flash.restart(); else bar.hub.setMode(entry.index, half.modelData[0]) }
                                    }
                                }
                            }
                            Glyph {
                                visible: entry.modelData.gear
                                anchors { right: parent.right; rightMargin: 9; verticalCenter: parent.verticalCenter }
                                text: "\ud83d\uddd7"; color: gearArea.containsMouse ? Theme.accent : Theme.muted; size: 16
                                MouseArea { id: gearArea; anchors { fill: parent; margins: -6 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onEntered: bar.hub.set_hint("Open this tool's window (Shift+Enter)"); onExited: bar.hub.set_hint("")
                                            onClicked: { all.toolPicked(entry.index); bar.hub.runTool(entry.index, true) } }
                            }
                        }
                    }
                }
            }
        }
    }

    Rectangle { y: bar.height; width: parent.width; height: 1; color: Theme.line; visible: dock.visible && bar.contentHeight > bar.height + 1 }
    Dock {
        id: dock
        x: 16; anchors { bottom: parent.bottom; bottomMargin: 16 }
        hub: all.hub; room: all.height; spare: all.height - bar.contentHeight - 28
        current: all.panel === "tools" ? all.tool - all.hub.tools.length : -1
        onPicked: index => all.toolPicked(all.hub.tools.length + index)
    }
    Rectangle { x: 6; y: dock.y; width: 3; height: dock.height; radius: 1.5; color: Theme.accent; visible: dock.visible && all.panel === "tools" && !bar.inTools }
}
