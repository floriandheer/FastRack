import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: page
    required property var hub
    readonly property var board: hub.overview
    signal touched()
    spacing: 20

    function sync() { list.currentIndex = board.rows.find(board.selected) }
    function move(dx, dy) {
        if (dx) { board.stepCategory(dx); return }
        const target = Math.max(0, Math.min(list.count - 1, list.currentIndex + dy))
        if (list.count) { board.select(board.rows.get(target).pid); list.positionViewAtIndex(target, ListView.Contain) }
    }
    function activate() { if (board.selected) hub.showProject(board.selected) }
    Connections { target: page.board; function onDetailsChanged() { page.sync() } function onBoardChanged() { page.sync() } }
    Component.onCompleted: sync()

    Column {
        Layout.preferredWidth: 180
        Layout.alignment: Qt.AlignTop
        spacing: 4
        Repeater {
            model: page.board.filters
            Rectangle {
                id: filter
                required property var modelData
                readonly property bool on: page.board.filter === modelData.key
                width: 180; height: 38; radius: 5
                color: on ? Theme.picked : filterArea.containsMouse ? Theme.hover : Theme.raised
                Rectangle { x: 12; anchors.verticalCenter: parent.verticalCenter; width: 9; height: 9; radius: 5; color: filter.modelData.color }
                Text { x: 32; anchors.verticalCenter: parent.verticalCenter; text: filter.modelData.name; color: filter.modelData.count ? Theme.fg : Theme.muted; font { pixelSize: 13; bold: filter.on } }
                Text { anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } text: filter.modelData.count; color: Theme.muted; font.pixelSize: 12 }
                MouseArea { id: filterArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { page.touched(); page.board.setCategory(filter.modelData.key) } }
            }
        }
        Heading { text: "ON THE BOARD"; topPadding: 14; bottomPadding: 4 }
        FlatButton { width: 180; text: "Starred + automatic"; on: page.board.rules.auto; onClicked: page.board.setRule("auto", true) }
        FlatButton { width: 180; text: "Starred only"; on: !page.board.rules.auto; onClicked: page.board.setRule("auto", false) }
        Text { visible: page.board.rules.auto; text: "Worked on in the last (days)"; color: Theme.muted; font.pixelSize: 12; topPadding: 6 }
        Pick { visible: page.board.rules.auto; width: 180; model: page.board.recentChoices; value: String(page.board.rules.recent_days); onPicked: t => page.board.setRule("recent_days", Number(t)) }
        Text { visible: page.board.rules.auto; text: "At least, per category"; color: Theme.muted; font.pixelSize: 12; topPadding: 6 }
        Pick { visible: page.board.rules.auto; width: 180; model: page.board.fewChoices; value: String(page.board.rules.few); onPicked: t => page.board.setRule("few", Number(t)) }
    }
    ColumnLayout {
        spacing: 12
        RowLayout {
            Text { text: "What you are working on"; color: Theme.fg; font { pixelSize: 22; bold: true } }
            Text { visible: page.board.busy; text: "reading folders\u2026"; color: Theme.muted; font.pixelSize: 12 }
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: page.board.rows
            clip: true; spacing: 3; reuseItems: true; currentIndex: -1
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            Text { visible: list.count === 0; text: "Nothing on the board here. Star a project (F) to keep it here."; color: Theme.muted; font.pixelSize: 14 }
            delegate: Rectangle {
                id: row
                required property int index
                required property string pid
                required property string name
                required property string sub
                required property string step
                required property color stepColor
                required property bool starred
                width: ListView.view.width; height: 58; radius: 5
                color: ListView.isCurrentItem ? Theme.picked : rowArea.containsMouse ? Theme.hover : Theme.raised
                Rectangle { width: 3; height: parent.height; radius: 2; color: Theme.accent; visible: row.ListView.isCurrentItem }
                Column {
                    anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                    width: parent.width * 0.58 - 14
                    spacing: 2
                    Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.name; color: Theme.fg; font { pixelSize: 14; weight: Font.DemiBold } }
                    Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: row.sub; color: Theme.muted; font.pixelSize: 12 }
                }
                Text {
                    x: parent.width * 0.6; width: parent.width * 0.4 - 50
                    anchors.verticalCenter: parent.verticalCenter
                    elide: Text.ElideRight; textFormat: Text.PlainText
                    text: row.step ? "\u25cf  " + row.step : ""; color: row.stepColor; font.pixelSize: 13
                }
                MouseArea {
                    id: rowArea
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { page.touched(); page.board.select(row.pid) }
                    onDoubleClicked: page.hub.showProject(row.pid)
                }
                Text {
                    anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                    text: row.starred ? "\u2605" : "\u2606"; color: row.starred ? Theme.star : "#6e7681"; font.pixelSize: 18
                    MouseArea { anchors { fill: parent; margins: -8 } cursorShape: Qt.PointingHandCursor; onClicked: { page.board.select(row.pid); page.board.do("star") } }
                }
            }
        }
    }
}
