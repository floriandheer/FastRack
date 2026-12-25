import QtQuick

// One of your websites: its name, and whether what is online is up to date.
Rectangle {
    id: tile
    property var site: ({})
    property bool chosen: false
    property bool navigable: true
    property bool enabledLook: true
    property bool focused: false            // the keyboard cursor inside a side panel (see NavPanel)
    signal clicked()
    signal rightClicked()
    property point at                       // where the right-click was, in the window
    signal doubleClicked()
    signal hinted(string text)
    objectName: "site-" + (site.pid || "")
    height: 48; radius: 5
    color: chosen ? Theme.picked : area.containsMouse || focused ? Theme.hover : Theme.raised
    border { width: focused ? 2 : 0; color: Theme.accent }
    Rectangle { width: 3; height: parent.height; radius: 2; color: Theme.accent; visible: tile.chosen }
    Column {
        anchors { left: parent.left; right: parent.right; leftMargin: 12; rightMargin: 8; verticalCenter: parent.verticalCenter }
        spacing: 2
        Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: tile.site.name || ""; color: Theme.fg; font { pixelSize: 13; weight: Font.DemiBold } }
        Text { width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: (tile.site.waiting ? "\u25cf  " : "") + (tile.site.status || " ")
               color: tile.site.waiting ? Theme.warning : Theme.muted; font.pixelSize: 12 }
    }
    MouseArea {
        id: area
        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onEntered: tile.hinted(tile.site.name + (tile.site.status ? "  \u00b7  " + tile.site.status : ""))
        onExited: tile.hinted("")
        onClicked: m => { if (m.button === Qt.RightButton) { tile.at = mapToItem(null, m.x, m.y); tile.rightClicked() } else tile.clicked() }
        onDoubleClicked: m => { if (m.button === Qt.LeftButton) tile.doubleClicked() }
    }
}
