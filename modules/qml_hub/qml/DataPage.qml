import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// What is yours and when it was last copied (DataMap.dataRows), and in the same way what your programs work from (softwareRows).
RowLayout {
    id: page
    required property var hub
    readonly property var map: hub.dataMap
    readonly property bool software: hub.placeList.dataPage === "software"
    property alias side: panel
    signal touched()
    spacing: 0
    function move(dx, dy) { map.step(dy || dx); show() }
    function activate() { if (map.selectedKey) map.editDataset(map.selectedKey) }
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
                PageTitle { objectName: "dataTitle"; text: page.software ? "Software" : "Collections" }
                Places { hub: page.hub }
                Text { Layout.fillWidth: true; leftPadding: 8; elide: Text.ElideRight; text: page.software ? "What your programs work from" : "What is yours, and when it was last copied"; color: Theme.muted; font.pixelSize: 13 }
                Repeater { model: page.software && main.width >= 700 ? page.map.softwareTools : []
                    FlatButton { required property var modelData; icon: modelData.icon; text: modelData.text; hint: modelData.hint; onHinted: t => page.hint(t); onClicked: page.map.useTool(modelData.key) } }
                FlatButton { visible: main.width >= 560; text: "Refresh"; hint: page.map.scanHint; onHinted: t => page.hint(t); onClicked: page.map.rescan() }
                FlatButton { objectName: "setUp"; visible: !page.software && main.width >= 400; text: "Set up"; hint: "All places, and the lists of groups, locations and transports"; onHinted: t => page.hint(t); onClicked: { page.touched(); page.hub.placeList.setUp() } }
                FlatButton { objectName: "backUpDue"; visible: page.map.due > 0; text: main.width >= 620 ? "Back up what is due (" + page.map.due + ")" : "Back up (" + page.map.due + ")"; base: Theme.accent
                             hint: "First shows what it will do"; onHinted: t => page.hint(t); onClicked: page.map.backUpDue() }
                FlatButton { visible: main.width >= 480; text: "+"; hint: page.software ? "Add a program" : "Add something of yours"; onHinted: t => page.hint(t); onClicked: page.map.newDataset("") }
            }
            Text { visible: list.count === 0; text: page.software ? "Nothing here yet. Every folder in the Software folder gets a row." : "Nothing here yet. Add something with +."; color: Theme.muted; font.pixelSize: 13 }
            ListView {
                id: list
                objectName: "dataRows"
                readonly property bool wide: width >= 480
                readonly property real stateWidth: 176
                readonly property real nameWidth: wide ? Math.min(270, width * 0.34) : width      // narrow: the state goes under the name
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true
                spacing: 1
                model: page.software ? page.map.softwareRows : page.map.dataRows
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                delegate: Item {
                    id: row
                    required property var modelData
                    readonly property bool isGroup: modelData.group !== undefined
                    readonly property bool on: !isGroup && page.map.selectedKey === modelData.key
                    width: list.width; height: isGroup ? 40 : 50
                    Heading { visible: row.isGroup; x: 6; y: 12; text: row.modelData.name || "" }
                    Rectangle {
                        visible: !row.isGroup
                        objectName: row.isGroup ? "" : "data-" + row.modelData.key
                        anchors.fill: parent
                        color: row.on ? Theme.picked : area.containsMouse ? Theme.hover : Theme.raised
                        Rectangle { width: 3; height: parent.height; color: Theme.accent; visible: row.on }
                        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onEntered: page.hint(row.modelData.hint || ""); onExited: page.hint("")
                                    onClicked: m => { page.touched(); page.map.select(row.modelData.key); if (m.button === Qt.RightButton) { panel.pointer = mapToItem(null, m.x, m.y); panel.openMore(true) } }
                                    onDoubleClicked: m => { if (m.button === Qt.LeftButton) page.map.editDataset(row.modelData.key) } }
                        Glyph { x: 12; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.icon || ""; size: 16 }
                        Text { x: 44; width: list.nameWidth - 54; anchors { verticalCenter: parent.verticalCenter; verticalCenterOffset: list.wide ? 0 : -9 }
                               elide: Text.ElideRight; textFormat: Text.PlainText; text: row.modelData.name || ""; color: Theme.fg; font { pixelSize: 13; bold: row.on } }
                        Text { visible: list.wide; x: list.nameWidth; width: parent.width - x - list.stateWidth - chips.width - 20; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText
                               text: row.modelData.where || ""; color: Theme.muted; font.pixelSize: 12 }
                        Row {
                            id: chips
                            visible: list.width >= 620
                            width: visible ? implicitWidth : 0
                            x: parent.width - list.stateWidth - width - 10; anchors.verticalCenter: parent.verticalCenter; spacing: 4
                            Repeater { model: row.modelData.links || []
                                FlatButton { required property var modelData; height: 24; size: 12; text: modelData.text; hint: modelData.hint; onHinted: t => page.hint(t); onClicked: page.map.open(modelData.path) } }
                        }
                        Text { x: list.wide ? parent.width - list.stateWidth : 44; width: parent.width - x - 14; anchors { verticalCenter: parent.verticalCenter; verticalCenterOffset: list.wide ? 0 : 9 }
                               elide: Text.ElideRight; textFormat: Text.PlainText
                               text: (({good: "\u2713  ", warning: "\u26a0  "})[row.modelData.tone] || "") + (row.modelData.state || ""); color: Theme[row.modelData.tone || "muted"]; font.pixelSize: 13 }
                    }
                }
            }
        }
    }

    DataPanel { id: panel; Layout.fillHeight: true; hub: page.hub; onKeysFree: page.touched() }
}
