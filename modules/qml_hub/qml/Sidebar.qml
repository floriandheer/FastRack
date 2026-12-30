import QtQuick
import QtQuick.Controls
import QtQuick.Shapes

// Where you can go: one strip with every place, first the Overview and the Sandbox, then the categories, then Business and the Data Manager.
// Beside it a list with what belongs to the place you are in: its tools, or the pages of Business and the Data Manager. Main.qml shows
// that part only when there is something in it and it isn't folded away.
Item {
    id: all
    required property var hub
    required property string panel
    required property int tool                  // the row of the list the keyboard is at
    property bool busy                          // a tool or the form of a new project is open: a click on the place itself goes back to it
    readonly property int railWidth: 74
    property bool narrow                        // a small window: the page needs the room
    readonly property int braceWidth: 18
    readonly property int listWidth: narrow ? 210 : 244
    readonly property bool listed: hub.tools.length + hub.placeList.rows.length > 0
    readonly property bool folded: hub.placeList.folded
    signal entered(string name)
    signal toolPicked(int index)
    width: railWidth + braceWidth + listWidth

    // A click on the place you are in folds its list away, and back.
    function press(key, right, shift) {
        entered("categories")
        const paged = key === "BUSINESS" || key === "DATA"
        if (right) {
            if (!paged) hub.select(key, false)
            hub.placeList.openSettings(key)
        } else if (hub.primaryKey === key && hub.selected.length === 1 && !busy && !shift && listed && (key !== "SANDBOX" || hub.placeList.folded))
            hub.placeList.fold(!hub.placeList.folded)
        else if (paged) hub.placeList.press(key)
        else hub.select(key, shift)
    }

    Rectangle {
        width: all.railWidth; height: parent.height
        color: Theme.raised
        Flickable {
            id: rail
            objectName: "strip"
            readonly property var sections: all.hub.sidebar.filter(s => s.items.length)
            readonly property int count: sections.reduce((n, s) => n + s.items.length, 0)
            // As high as fits. In a low window only the icons are left, and the bar at the bottom says the name.
            readonly property int side: Math.max(30, Math.min(52, Math.floor((height - 16 - 13 * (sections.length - 1)) / Math.max(1, count)) - 4))
            readonly property bool named: side >= 42
            // The middle of the place you are in, in the sidebar: the brace points at it.
            readonly property real middle: {
                let y = 8 - contentY
                for (const section of sections) {
                    const at = section.items.findIndex(i => i.key === all.hub.primaryKey)
                    if (at >= 0) return y + at * (side + 4) + side / 2
                    y += section.items.length * (side + 4) + 13
                }
                return y
            }
            anchors.fill: parent
            contentHeight: places.height + 16
            clip: contentHeight > height
            interactive: clip
            boundsBehavior: Flickable.StopAtBounds
            function show(top, height) { contentY = Math.max(0, Math.min(contentHeight - rail.height, Math.max(top + height + 8 - rail.height, Math.min(contentY, top - 8)))) }
            Column {
                id: places
                x: 6; y: 8
                width: parent.width - 12
                Repeater {
                    model: rail.sections
                    Column {
                        id: section
                        required property var modelData
                        required property int index
                        width: places.width
                        Item { visible: section.index > 0; width: parent.width; height: 13
                               Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: 4; width: 36; height: 1; color: Theme.line } }
                        Repeater {
                            model: section.modelData.items
                            Item {
                                id: place
                                required property var modelData
                                readonly property bool on: all.hub.selected.includes(modelData.key)
                                readonly property color ink: on ? Theme.light ? Theme.on(modelData.color) : Theme.onColor : Theme.tint(modelData.color)
                                readonly property bool here: on && all.panel === "categories"
                                onHereChanged: if (here) rail.show(mapToItem(rail.contentItem, 0, 0).y, height)
                                objectName: "place_" + modelData.key
                                width: places.width; height: rail.side + 4
                                Rectangle {
                                    width: parent.width; height: rail.side; radius: 8
                                    color: place.on ? place.modelData.color : area.containsMouse ? Theme.hover : "transparent"
                                    // Which of several selected categories the buttons beside the page's title are for.
                                    border { width: place.on && all.hub.selected.length > 1 && all.hub.primaryKey === place.modelData.key ? 2 : 0; color: Theme.strong }
                                    Column {
                                        anchors.centerIn: parent
                                        spacing: 1
                                        Glyph { anchors.horizontalCenter: parent.horizontalCenter; text: place.modelData.icon; size: 19; color: place.ink }
                                        Text {
                                            id: name
                                            visible: rail.named
                                            // A name that is too long for the strip: its first word ("Data").
                                            readonly property bool fits: whole.advanceWidth <= places.width - 2
                                            anchors.horizontalCenter: parent.horizontalCenter
                                            width: Math.min(implicitWidth, places.width - 2); elide: Text.ElideRight
                                            text: fits ? place.modelData.name : place.modelData.name.split(" ")[0]; textFormat: Text.PlainText
                                            color: place.on ? Theme.on(place.modelData.color) : Theme.fg
                                            font { pixelSize: 11; weight: Font.DemiBold }
                                            TextMetrics { id: whole; font: name.font; text: place.modelData.name }
                                        }
                                    }
                                }
                                MouseArea {
                                    id: area
                                    anchors { fill: parent; bottomMargin: 4 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onEntered: all.hub.set_hint(place.modelData.name + (place.modelData.shortcut ? "  \u00b7  " + place.modelData.shortcut : ""))
                                    onExited: all.hub.set_hint("")
                                    onClicked: m => all.press(place.modelData.key, m.button === Qt.RightButton, !!(m.modifiers & Qt.ShiftModifier))
                                }
                            }
                        }
                    }
                }
            }
        }
        // The keyboard is at the left: on the strip, or in the list, where the row itself has a blue edge.
        Rectangle { objectName: "leftBar"; width: 3; height: parent.height; color: Theme.accent; visible: all.panel === "categories" || all.panel === "tools" }
    }

    // A narrow strip that folds the list out and in with a click. Its brace points at the place you are in: around the whole list, or
    // when that is folded away only as high as the place.
    Rectangle {
        id: fold
        objectName: "foldList"
        visible: all.listed
        x: all.railWidth; width: all.braceWidth; height: parent.height
        color: foldArea.containsMouse ? Theme.hover : "transparent"
        readonly property color ink: foldArea.containsMouse ? Theme.accent : Theme.muted
        property real tip: Math.max(20, Math.min(height - 20, rail.middle))
        readonly property real first: all.folded ? tip - 18 : 8
        readonly property real last: all.folded ? tip + 18 : height - 8
        Behavior on tip { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: fold.ink; strokeWidth: 1.5; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                startX: 11; startY: fold.first
                PathQuad { x: 7; y: fold.first + 5; controlX: 7; controlY: fold.first }
                PathLine { x: 7; y: fold.tip - 5 }
                PathQuad { x: 2; y: fold.tip; controlX: 7; controlY: fold.tip }
                PathQuad { x: 7; y: fold.tip + 5; controlX: 7; controlY: fold.tip }
                PathLine { x: 7; y: fold.last - 5 }
                PathQuad { x: 11; y: fold.last; controlX: 7; controlY: fold.last }
            }
        }
        Text { x: 10; y: fold.tip - height / 2 - 1; text: all.folded ? "\u203a" : "\u2039"; color: fold.ink; font { pixelSize: 18; bold: true } }
        MouseArea { id: foldArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: all.hub.set_hint((all.folded ? "Show" : "Fold away") + " the list of " + all.hub.listTitle + "  \u00b7  Q"); onExited: all.hub.set_hint("")
                    onClicked: { if (all.panel === "tools") all.entered("categories"); all.hub.placeList.fold(!all.folded) } }
    }

    Item {
        id: list
        objectName: "placeList"
        x: all.railWidth + all.braceWidth
        width: all.listWidth; height: parent.height
        visible: all.listed && !all.folded
        Text { x: 8; y: 16; width: parent.width - 16; elide: Text.ElideRight; text: all.hub.listTitle; textFormat: Text.PlainText; color: Theme.fg; font { pixelSize: 18; bold: true } }

        PlacesBox {
            id: pages
            bare: true
            visible: rows.length > 0
            x: 0; y: 52; width: parent.width - 6
            height: Math.min(full, parent.height - y - 8)
            title: ""; rows: all.hub.placeList.rows; active: all.hub.placeList.active; current: all.panel === "tools" ? all.tool : -1
            rowHeight: 34
            onHinted: text => all.hub.set_hint(text)
            onPicked: index => { all.toolPicked(index); all.hub.placeList.open(index, false) }
        }

        Flickable {
            id: flick
            visible: all.hub.tools.length > 0
            x: 0; y: 52; width: parent.width - 6; height: parent.height - y - 8
            contentHeight: toolRows.height
            clip: contentHeight > height
            interactive: clip
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: flick.clip ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff; width: 8 }
            readonly property int at: all.panel === "tools" ? all.tool : -1
            onAtChanged: reveal()
            onHeightChanged: reveal()
            function reveal() {
                const row = tools.itemAt(at)
                if (row) contentY = Math.max(0, Math.min(contentHeight - height, Math.max(row.y + row.height - height, Math.min(contentY, row.y))))
            }
            Column {
                id: toolRows
                objectName: "tools"
                width: parent.width
            Repeater {
                id: tools
                model: all.hub.tools
                Column {
                    id: entry
                    required property var modelData
                    required property int index
                    readonly property bool here: all.panel === "tools" && all.tool === index
                    width: toolRows.width
                    Text { visible: text !== ""; text: entry.modelData.header; color: Theme.muted; font.pixelSize: 12; topPadding: 6; bottomPadding: 4 }
                    Rectangle {
                        width: toolRows.width; height: 36; radius: 5
                        color: entry.here || toolArea.containsMouse ? Theme.hover : "transparent"
                        border { width: entry.here ? 2 : 0; color: Theme.accent }
                        Glyph { x: 8; anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.icon; color: Theme.tint(entry.modelData.color); size: 16 }
                        Text { x: 34; width: parent.width - 38 - (entry.modelData.gear ? 28 : 0) - (entry.modelData.mode ? 36 : 0); anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.name; color: Theme.fg; font.pixelSize: 13; elide: Text.ElideRight }
                        MouseArea {
                            id: toolArea
                            anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onEntered: all.hub.set_hint(entry.modelData.hint)
                            onExited: all.hub.set_hint("")
                            onClicked: { all.toolPicked(entry.index); all.hub.runTool(entry.index, false) }
                        }
                        Rectangle {
                            id: sw
                            visible: entry.modelData.mode !== ""
                            anchors { right: parent.right; rightMargin: 32; verticalCenter: parent.verticalCenter }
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
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: if (entry.modelData.locked) flash.restart(); else all.hub.setMode(entry.index, half.modelData[0]) }
                                }
                            }
                        }
                        Glyph {
                            visible: entry.modelData.gear
                            anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                            text: "\ud83d\uddd7"; color: gearArea.containsMouse ? Theme.accent : Theme.muted; size: 16
                            MouseArea { id: gearArea; anchors { fill: parent; margins: -6 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onEntered: all.hub.set_hint("Open this tool's window (Shift+Enter)"); onExited: all.hub.set_hint("")
                                        onClicked: { all.toolPicked(entry.index); all.hub.runTool(entry.index, true) } }
                        }
                    }
                }
            }
            }
        }
    }
}
