import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The devices of the Data Manager, each with a button for what is in its folder (DataMap.devices).
RowLayout {
    id: page
    required property var hub
    readonly property var map: hub.dataMap
    property alias side: panel
    signal touched()
    spacing: 0
    function move(dx, dy) { map.stepDevice(dy || dx); show() }
    function activate() { if (map.onDevice) map.editDataset(map.selectedKey) }
    function refresh() { map.rescan() }
    function show() { const i = list.model.findIndex(r => r.key && r.key === map.selectedKey); if (i >= 0) list.positionViewAtIndex(i, ListView.Contain) }
    function hint(t) { hub.set_hint(t) }

    Item {
        id: main
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 100
        ColumnLayout {
            anchors { fill: parent; margins: 20 }
            spacing: 12
            RowLayout {
                spacing: 8
                PageTitle { objectName: "hardwareTitle"; text: "Hardware" }
                Places { hub: page.hub }
                Text { Layout.fillWidth: true; leftPadding: 8; elide: Text.ElideRight; text: "Your devices, and the files that go with them"; color: Theme.muted; font.pixelSize: 13 }
                FlatButton { objectName: "addAll"; visible: page.map.newDevices > 1 && main.width >= 620; text: "Add all " + page.map.newDevices; hint: "Put every new folder in the list"; onHinted: t => page.hint(t); onClicked: page.map.addDevice("") }
                FlatButton { visible: main.width >= 480; text: "Refresh"; hint: page.map.scanHint; onHinted: t => page.hint(t); onClicked: page.map.rescan() }
                FlatButton { visible: main.width >= 400; text: "+ Device"; hint: "One that has no folder yet"; onHinted: t => page.hint(t); onClicked: page.map.newDevice() }
            }
            Text { visible: text !== ""; Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: page.map.hardwareNote; color: Theme.muted; font.pixelSize: 13 }
            ListView {
                id: list
                objectName: "devices"
                readonly property real nameWidth: Math.max(150, Math.min(300, width * 0.36))
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true
                spacing: 1
                model: page.map.deviceRows
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: row
                    required property var modelData
                    readonly property bool on: !!modelData.key && page.map.selectedKey === modelData.key
                    objectName: "device-" + modelData.name
                    width: list.width; height: Math.max(56, chips.height + 20)
                    color: on ? Theme.picked : area.containsMouse ? Theme.hover : Theme.raised
                    Rectangle { width: 3; height: parent.height; color: Theme.accent; visible: row.on }
                    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: row.modelData.key ? Qt.PointingHandCursor : Qt.ArrowCursor
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                onClicked: m => { page.touched(); if (!row.modelData.key) return; page.map.select(row.modelData.key); if (m.button === Qt.RightButton) { panel.pointer = mapToItem(null, m.x, m.y); panel.openMore(true) } }
                                onDoubleClicked: m => { if (row.modelData.key && m.button === Qt.LeftButton) page.map.editDataset(row.modelData.key) } }
                    Glyph { x: 12; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.icon; size: 18; opacity: row.modelData.new ? 0.6 : 1 }
                    Column {
                        x: 46; width: list.nameWidth - 54; anchors.verticalCenter: parent.verticalCenter; spacing: 2
                        Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.modelData.name; color: Theme.fg; font { pixelSize: 13; bold: row.on } }
                        Text { visible: text !== ""; width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.modelData.gapText ? "\u26a0  " + row.modelData.gapText : row.modelData.sub
                               color: row.modelData.gapText ? Theme.warning : Theme.muted; font.pixelSize: 12 }
                    }
                    Flow {
                        id: chips
                        x: list.nameWidth; width: parent.width - x - (add.visible ? add.width + 24 : 14); anchors.verticalCenter: parent.verticalCenter; spacing: 6
                        Repeater { model: row.modelData.links
                            FlatButton { required property var modelData; height: 28; icon: modelData.icon; text: modelData.text; hint: modelData.hint; onHinted: t => page.hint(t)
                                         onClicked: modelData.show ? page.map.show(modelData.path) : page.map.open(modelData.path) } }
                    }
                    FlatButton { id: add; visible: row.modelData.new; anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } height: 28; text: "Add"; base: Theme.accent
                                 hint: "Put it in the list, for its notes, programs and preferences"; onHinted: t => page.hint(t); onClicked: page.map.addDevice(row.modelData.folder) }
                }
            }
        }
    }

    DataPanel { id: panel; Layout.fillHeight: true; hub: page.hub; devices: true; onKeysFree: page.touched() }
}
