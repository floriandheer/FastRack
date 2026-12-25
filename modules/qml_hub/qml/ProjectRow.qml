import QtQuick

// One project in the timeline. By date, its year is in the margin of the first one.
Item {
    id: row
    required property var project
    required property string heading
    readonly property var p: project
    property bool chosen
    property bool apart             // some room above: another year or client starts here
    property bool byDate
    property var at: []             // where the columns start, and the last one ends
    property real unit: 1
    property int detail: 2          // 0: only the name, 1: also the client and the kind's icon, 2: all of it
    signal clicked(var mouse)
    signal opened()
    signal moreAsked(point at)

    height: body.y + body.height
    component Cell: Text {
        property real unit: 1
        height: 36 * unit; verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight; textFormat: Text.PlainText
        color: Theme.muted; font.pixelSize: 14 * unit
    }
    Cell { visible: row.byDate; unit: row.unit; y: body.y; text: row.heading; font { pixelSize: 23 * unit; weight: Font.Light } }
    Rectangle { visible: row.byDate; x: 88 * row.unit; y: body.y; width: 1; height: body.height; color: Theme.line }
    Rectangle {
        id: body
        x: row.byDate ? 96 * row.unit : 0; y: row.apart ? 18 * row.unit : 0
        width: parent.width - x; height: 36 * row.unit; radius: 6
        color: row.chosen ? Theme.picked : area.containsMouse ? Theme.raised : "transparent"
        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: m => m.button === Qt.RightButton ? row.moreAsked(mapToItem(null, m.x, m.y)) : row.clicked(m)
                    onDoubleClicked: m => { if (m.button === Qt.LeftButton) row.opened() } }
    }
    Item {
        y: body.y; width: parent.width; height: body.height
        opacity: row.p.archived ? 0.6 : 1
        Cell { unit: row.unit; x: row.byDate ? 110 * unit : row.at[0]; text: row.p.day; color: Theme.faint; font.pixelSize: 13 * unit }
        Cell { unit: row.unit; x: row.at[1]; width: row.at[2] - x - 16; text: row.p.name; color: Theme.fg; font { pixelSize: 15 * unit; weight: Font.DemiBold } }
        Cell { visible: row.detail > 0; unit: row.unit; x: row.at[2]; width: row.at[3] - x - 16; text: row.p.client }
        Glyph { visible: row.detail > 0; x: row.at[3]; anchors.verticalCenter: parent.verticalCenter; text: row.p.icon; color: Theme.tint(row.p.color); size: 13 * row.unit }
        Cell { visible: row.detail > 1; unit: row.unit; x: row.at[3] + 25 * unit; width: row.at[4] - x; text: row.p.about }
        Cell { visible: row.detail > 0; unit: row.unit; anchors { right: star.left; rightMargin: 8 } text: row.p.state; color: Theme.faint; font.pixelSize: 13 * unit }
        Cell { id: star; unit: row.unit; anchors { right: parent.right; rightMargin: 14 } width: 16 * unit; text: row.p.starred ? "\u2605" : ""; color: Theme.star }
    }
}
