import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    required property var hub
    readonly property var board: hub.overview
    signal touched()
    signal moreAsked(point at)
    spacing: 12

    function sync() { list.currentIndex = board.rows.find(board.selected) }
    function move(dx, dy) {
        if (board.stepSite(dx, dy)) return
        if (dx) { board.stepCategory(dx); return }
        const target = Math.max(0, Math.min(list.count - 1, list.currentIndex + dy))
        if (list.count) { board.select(board.rows.get(target).pid); list.positionViewAtIndex(target, ListView.Contain) }
    }
    function activate() { if (board.selected) hub.tracker.do("open") }
    Connections { target: page.board; function onSelectionChanged() { page.sync() } function onBoardChanged() { page.sync() } }
    Component.onCompleted: sync()

    RowLayout {
        spacing: 8
        Text { Layout.fillWidth: true; Layout.maximumWidth: implicitWidth; text: "What you are working on"; elide: Text.ElideRight; color: Theme.fg; font { pixelSize: 22; bold: true } }
        Places { hub: page.hub; compact: page.width < 640 }
        Text { Layout.fillWidth: true; elide: Text.ElideRight; text: page.board.busy ? "reading folders\u2026" : ""; color: Theme.muted; font.pixelSize: 13 }
    }
    Flow {
        Layout.fillWidth: true
        spacing: 10
        Segments {
            objectName: "categoryFilter"
            // All last, as over the projects. With little room, the categories without a project here are left out.
            options: page.board.filters.filter(f => page.width >= 700 || f.count || f.key === "*" || f.key === page.board.filter)
                                       .map(f => [f.key === "*" ? "all" : f.key, f.name + (f.count ? "  " + f.count : ""), "Left and Right step through these"])
            value: page.board.filter === "*" ? "all" : page.board.filter
            onPicked: key => { page.touched(); page.board.setCategory(key === "all" ? "*" : key) }
            onHinted: t => page.hub.set_hint(t)
        }
        FlatButton {
            id: rule
            objectName: "boardRule"
            text: (page.board.rules.auto ? "\u2605 Starred + automatic" : "\u2605 Starred only") + "  \u25be"
            hint: "Which projects are on this board"
            onHinted: t => page.hub.set_hint(t)
            onClicked: rules.opened ? rules.close() : rules.open()
            Popup {
                id: rules
                objectName: "boardRules"
                y: rule.height + 4; padding: 14; focus: true
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                onClosed: page.touched()            // the keys go back to the board
                background: Rectangle { color: Theme.card; radius: 6; border.color: Theme.line }
                contentItem: Column {
                    spacing: 6
                    Heading { text: "ON THE BOARD"; topPadding: 0 }
                    Segments {
                        options: [["auto", "Starred + automatic", "Starred projects, and the ones you worked on"], ["starred", "Starred only", "Only the projects you starred"]]
                        value: page.board.rules.auto ? "auto" : "starred"
                        onPicked: key => page.board.setRule("auto", key === "auto")
                        onHinted: t => page.hub.set_hint(t)
                    }
                    Text { visible: page.board.rules.auto; text: "Worked on in the last (days)"; color: Theme.muted; font.pixelSize: 12; topPadding: 6 }
                    Pick { visible: page.board.rules.auto; width: 180; model: page.board.recentChoices; value: String(page.board.rules.recent_days); onPicked: t => page.board.setRule("recent_days", Number(t)) }
                    Text { visible: page.board.rules.auto; text: "At least, per category"; color: Theme.muted; font.pixelSize: 12; topPadding: 6 }
                    Pick { visible: page.board.rules.auto; width: 180; model: page.board.fewChoices; value: String(page.board.rules.few); onPicked: t => page.board.setRule("few", Number(t)) }
                }
            }
        }
    }
    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        model: page.board.rows
        clip: true; spacing: 3; reuseItems: true; currentIndex: -1
        cacheBuffer: 0              // no rows ahead: Qt warns when the board gets shorter while it makes them
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        Text { visible: list.count === 0; text: "Nothing on the board here. Star a project (F) to keep it here."; color: Theme.muted; font.pixelSize: 13 }
        delegate: Rectangle {
            id: row
            required property int index
            required property string pid
            required property string name
            required property string sub
            required property string icon
            required property color tint
            required property string step
            required property color stepColor
            required property bool starred
            width: ListView.view.width; height: 58; radius: 5
            color: ListView.isCurrentItem ? Theme.picked : rowArea.containsMouse ? Theme.hover : Theme.raised
            Rectangle { width: 3; height: parent.height; radius: 2; color: Theme.accent; visible: row.ListView.isCurrentItem }
            Rectangle {         // as on the cards of its category
                x: 10; anchors.verticalCenter: parent.verticalCenter
                width: 40; height: 40; radius: 8
                color: Qt.alpha(row.tint, 0.15)
                Glyph { anchors.centerIn: parent; text: row.icon; color: Theme.tint(row.tint); size: 18 }
            }
            Column {
                anchors { left: parent.left; leftMargin: 64; verticalCenter: parent.verticalCenter }
                width: parent.width * 0.58 - 64
                spacing: 2
                Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.name; color: Theme.fg; font { pixelSize: 13; weight: Font.DemiBold } }
                Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.sub; color: Theme.muted; font.pixelSize: 12 }
            }
            Text {
                x: parent.width * 0.6; width: parent.width * 0.4 - 50
                anchors.verticalCenter: parent.verticalCenter
                elide: Text.ElideRight; textFormat: Text.PlainText
                text: row.step ? "\u25cf  " + row.step : ""; color: Theme.ink(row.stepColor); font.pixelSize: 13
            }
            MouseArea {
                id: rowArea
                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onClicked: m => { page.touched(); page.board.select(row.pid); if (m.button === Qt.RightButton) page.moreAsked(mapToItem(null, m.x, m.y)) }
                onDoubleClicked: m => { if (m.button === Qt.LeftButton) page.hub.tracker.openFolderOf(row.pid) }
            }
            Text {
                anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                text: row.starred ? "\u2605" : "\u2606"; color: row.starred ? Theme.star : Theme.off; font.pixelSize: 18
                MouseArea { anchors { fill: parent; margins: -8 } cursorShape: Qt.PointingHandCursor; onClicked: { page.board.select(row.pid); page.hub.tracker.star() } }
            }
        }
    }
    // Two rows below the list, each with a sign in front that says what is in it.
    component SignedRow: Item {
        id: signed
        property string icon
        property real line              // the height of its first line: the sign is in the middle of that
        readonly property int room: 32
        Layout.fillWidth: true
        Glyph { objectName: "sign-" + signed.icon; x: 2; y: (signed.line - height) / 2; text: signed.icon; color: Theme.muted; size: 16 }
    }
    SignedRow {             // "Run again", one line: what doesn't fit is in Ctrl+K
        id: tools
        icon: "code"; line: 30
        visible: page.hub.recents.rows.length > 0
        Layout.preferredHeight: 30
        Flow {
            objectName: "runAgain"
            x: tools.room; width: Math.max(0, page.width - x); height: 30
            spacing: 6; clip: true
            Repeater {
                model: page.hub.recents.rows
                FlatButton {
                    required property var modelData
                    required property int index
                    width: Math.min(implicitWidth, 280, parent.width)
                    icon: modelData.icon; iconInk: Theme.tint(modelData.color)
                    text: [modelData.name, modelData.about, modelData.window ? "its window" : ""].filter(x => x).join("  \u00b7  ")
                    hint: modelData.when + "  \u00b7  " + modelData.text + (modelData.both && !modelData.window ? "  \u00b7  Right-click: its window" : "")
                    onHinted: t => page.hub.set_hint(t)
                    onClicked: { page.touched(); page.hub.recents.again(index, false) }
                    onRightClicked: { page.touched(); page.hub.recents.again(index, true) }
                }
            }
        }
    }
    SignedRow {             // your ongoing websites, always in this place and order
        id: websites
        icon: "globe"; line: 56
        visible: page.board.sites.length > 0
        Layout.preferredHeight: families.height; Layout.maximumHeight: Math.max(76, page.height * 0.35)
        Flickable {
            objectName: "sites"
            x: websites.room; width: Math.max(0, page.width - x); height: parent.height
            contentHeight: families.height
            clip: true; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            Flow {
                id: families
                width: parent.width
                spacing: 8
                Repeater {
                    model: page.board.sites
                    Rectangle {         // a site with the ones under it
                        id: family
                        required property var modelData
                        readonly property int across: Math.max(1, Math.min(modelData.length, Math.floor((families.width - 8) / 170)))
                        readonly property real each: Math.min(210, (families.width - 8 - (across - 1) * 4) / across)
                        width: across * each + (across - 1) * 4 + 8; height: tiles.height + 8
                        radius: 8; color: Theme.card; border.color: Theme.line
                        Flow {
                            id: tiles
                            x: 4; y: 4; width: parent.width - 8
                            spacing: 4
                            Repeater {
                                model: family.modelData
                                SiteTile {
                                    required property var modelData
                                    site: modelData; width: Math.floor(family.each); chosen: page.board.selected === modelData.pid
                                    onClicked: { page.touched(); page.board.select(modelData.pid) }
                                    onRightClicked: { page.touched(); page.board.select(modelData.pid); page.moreAsked(at) }
                                    onDoubleClicked: page.hub.tracker.openFolderOf(modelData.pid)
                                    onHinted: t => page.hub.set_hint(t)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
