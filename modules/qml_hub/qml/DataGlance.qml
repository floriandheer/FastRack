import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The first page of the Data Manager: what is late, each of its pages in short, the last copies and what is around (DataMap.glance).
RowLayout {
    id: page
    required property var hub
    readonly property var map: hub.dataMap
    readonly property var g: map.glance
    property alias side: panel
    signal touched()
    spacing: 0
    function move(dx, dy) { map.step(dy || dx) }
    function activate() { if (map.selectedKey) map.editDataset(map.selectedKey) }
    function refresh() { map.rescan() }
    function hint(t) { hub.set_hint(t) }

    component Box: Rectangle {
        default property alias rest: inside.data
        property string title
        Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; Layout.preferredWidth: 100
        implicitHeight: inside.height + 28
        radius: Theme.round; color: Theme.raised
        Column { id: inside; x: 16; y: 12; width: parent.width - 32; spacing: 8
            Heading { visible: text !== ""; text: parent.parent.title; topPadding: 0 } }
    }
    component Line: Item {
        id: line
        property string text
        property string says
        property color ink: Theme.muted
        width: parent.width; height: 22
        Text { width: parent.width - value.width - 10; elide: Text.ElideRight; textFormat: Text.PlainText; text: line.text; color: Theme.fg; font.pixelSize: 13 }
        Text { id: value; anchors.right: parent.right; textFormat: Text.PlainText; text: line.says; color: line.ink; font.pixelSize: 13 }
    }

    Item {
        id: main
        readonly property bool wide: width >= 620
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 100
        RowLayout {
            id: heading
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 20 }
            spacing: 8
            PageTitle { objectName: "glanceTitle"; text: "Data" }
            Places { hub: page.hub }
            Item { Layout.fillWidth: true }
            FlatButton { visible: main.width >= 480; text: "Refresh"; hint: page.map.scanHint; onHinted: t => page.hint(t); onClicked: page.map.rescan() }
            FlatButton { objectName: "backUpDue"; visible: page.map.due > 0; text: main.wide ? "Back up what is due (" + page.map.due + ")" : "Back up (" + page.map.due + ")"; base: Theme.accent
                         hint: "First shows what it will do"; onHinted: t => page.hint(t); onClicked: page.map.backUpDue() }
        }
        Flickable {
            anchors { left: parent.left; right: parent.right; top: heading.bottom; bottom: parent.bottom; margins: 20; topMargin: 12 }
            contentHeight: content.height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            ColumnLayout {
                id: content
                width: parent.width
                spacing: 12
                Box {
                    Text { objectName: "glanceSays"; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: page.g.says; color: Theme[page.g.tone]; font { pixelSize: 18; bold: true } }
                    Text { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: page.g.about; color: Theme.muted; font.pixelSize: 13 }
                    Repeater {
                        model: page.g.late
                        Rectangle {
                            id: row
                            required property var modelData
                            readonly property bool on: page.map.selectedKey === modelData.key
                            objectName: "late-" + modelData.key
                            width: parent.width; height: 40; radius: 5
                            color: on ? Theme.picked : area.containsMouse ? Theme.hover : Theme.bg
                            MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; acceptedButtons: Qt.LeftButton | Qt.RightButton
                                        onEntered: page.hint(row.modelData.hint); onExited: page.hint("")
                                        onClicked: m => { page.touched(); page.map.select(row.modelData.key); if (m.button === Qt.RightButton) { panel.pointer = mapToItem(null, m.x, m.y); panel.openMore(true) } }
                                        onDoubleClicked: m => { if (m.button === Qt.LeftButton) page.map.editDataset(row.modelData.key) } }
                            Glyph { x: 10; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.icon; size: 16 }
                            Text { x: 40; width: parent.width - x - state.width - 24; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.modelData.name; color: Theme.fg; font { pixelSize: 13; bold: row.on } }
                            Text { id: state; anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } textFormat: Text.PlainText; text: "\u26a0  " + row.modelData.state; color: Theme.warning; font.pixelSize: 13 }
                        }
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: main.wide ? 3 : 1; columnSpacing: 12; rowSpacing: 12
                    Repeater {
                        model: page.g.pages
                        Rectangle {
                            id: card
                            required property var modelData
                            objectName: "glance-" + modelData.key
                            Layout.fillWidth: true; Layout.preferredWidth: 100
                            implicitHeight: 84; radius: Theme.round
                            color: cardArea.containsMouse ? Theme.hover : Theme.raised
                            MouseArea { id: cardArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: page.hub.placeList.showPage(card.modelData.key) }
                            Glyph { x: 16; y: 11; text: card.modelData.icon; size: 16 }
                            Text { x: 44; y: 13; width: parent.width - 56; elide: Text.ElideRight; text: card.modelData.name; color: Theme.fg; font { pixelSize: 13; bold: true } }
                            Text { x: 16; y: 36; width: parent.width - 28; elide: Text.ElideRight; text: card.modelData.count; color: Theme.muted; font.pixelSize: 12 }
                            Text { x: 16; y: 56; width: parent.width - 28; elide: Text.ElideRight; text: card.modelData.says; color: Theme[card.modelData.tone]; font.pixelSize: 12 }
                        }
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: main.wide ? 2 : 1; columnSpacing: 12; rowSpacing: 12
                    Box {
                        title: "LAST COPIES"
                        Text { visible: !page.g.recent.length; width: parent.width; wrapMode: Text.Wrap; text: "None known yet. FastRack keeps the date of every copy from now on."; color: Theme.muted; font.pixelSize: 13 }
                        Repeater { model: page.g.recent
                            Line { required property var modelData; text: modelData.text; says: modelData.when } }
                    }
                    Box {
                        title: "NAS AND DRIVES"
                        Repeater { model: page.g.around
                            Line { required property var modelData; text: modelData.text; says: modelData.says; ink: Theme[modelData.tone] } }
                        Repeater { model: page.g.drives
                            Column {
                                id: drive
                                required property var modelData
                                width: parent.width; spacing: 2
                                Line { text: drive.modelData.name; says: drive.modelData.text; ink: drive.modelData.low ? Theme.warning : Theme.muted }
                                Rectangle { visible: drive.modelData.part > 0; width: parent.width; height: 4; radius: 2; color: Theme.button
                                    Rectangle { width: parent.width * drive.modelData.part; height: 4; radius: 2; color: drive.modelData.low ? Theme.warning : Theme.accent } }
                            } }
                        Text { visible: !page.g.around.length && !page.g.drives.length; text: "Looking\u2026"; color: Theme.muted; font.pixelSize: 13 }
                    }
                }
            }
        }
    }

    DataPanel { id: panel; Layout.fillHeight: true; hub: page.hub; nothing: page.g.late.length ? "Select one of the list" : "Nothing is late. Your data is under Collections, Software and Hardware."; onKeysFree: page.touched() }
}
