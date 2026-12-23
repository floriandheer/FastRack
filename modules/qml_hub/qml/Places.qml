import QtQuick

// Beside a page's title: the category's folder, notes and settings.
Row {
    id: places
    required property var hub
    property bool compact           // little room: only the icons
    spacing: 6

    component Place: Rectangle {
        id: place
        property string icon
        property string text
        property string hint
        property color ink
        signal clicked()
        width: words.width + (label.visible ? 20 : 14); height: 30; radius: 5
        color: area.containsMouse ? Theme.hover : Theme.raised
        border { width: 1; color: Theme.line }
        Row {
            id: words
            anchors.centerIn: parent
            spacing: 5
            Glyph { anchors.verticalCenter: parent.verticalCenter; text: place.icon; color: place.ink; size: 14 }
            Text { id: label; visible: !places.compact; anchors.verticalCenter: parent.verticalCenter; text: place.text; textFormat: Text.PlainText; color: Theme.fg; font { family: "Segoe UI"; pixelSize: 13 } }
        }
        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: places.hub.set_hint(place.hint); onExited: places.hub.set_hint(""); onClicked: place.clicked() }
    }

    Place { objectName: "folderButton"; visible: places.hub.folderLabel !== ""; icon: "\ud83d\udcc2"; ink: Theme.accent; text: places.hub.folderLabel
            hint: "Open this category's folder  \u00b7  G or 0"; onClicked: places.hub.openCategoryFolder() }
    Place { objectName: "notesButton"; icon: "\ud83d\udcdd"; ink: Theme.star; text: places.hub.notesLabel
            hint: "Open this category's notes  \u00b7  N or ."; onClicked: places.hub.openNotes() }
    Place { objectName: "settingsButton"; visible: places.hub.hasSettings; icon: "\u2699"; ink: Theme.muted; text: places.hub.settingsLabel
            hint: "This category's settings"; onClicked: places.hub.openSettings(places.hub.primaryKey) }
}
