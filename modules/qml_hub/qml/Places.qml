import QtQuick

// Beside a page's title: the category's folder, notes and settings.
Row {
    id: places
    required property var hub
    property bool compact: Theme.compact        // little room: only the icons
    spacing: 6
    readonly property bool inData: hub.view === "data"        // the Data Manager keeps its own behind this: DataSetup.qml

    component Place: Rectangle {
        id: place
        property string icon
        property string text
        property string hint
        property color ink
        property bool usable: true
        signal clicked()
        width: words.width + (label.visible ? 20 : 14); height: 30; radius: 5
        opacity: usable ? 1 : 0.45
        color: usable && area.containsMouse ? Theme.hover : Theme.raised
        border { width: 1; color: Theme.line }
        Row {
            id: words
            anchors.centerIn: parent
            spacing: 5
            Glyph { anchors.verticalCenter: parent.verticalCenter; text: place.icon; color: place.ink; size: 14 }
            Text { id: label; visible: !places.compact; anchors.verticalCenter: parent.verticalCenter; text: place.text; textFormat: Text.PlainText; color: Theme.fg; font.pixelSize: 13 }
        }
        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: place.usable ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onEntered: places.hub.set_hint(place.hint); onExited: places.hub.set_hint(""); onClicked: if (place.usable) place.clicked() }
    }

    Place { objectName: "folderButton"; visible: usable || places.hub.view === "data"; usable: places.hub.folderLabel !== ""; icon: "\ud83d\udcc2"; ink: Theme.accent; text: places.hub.folderLabel || "Folder"
            hint: usable ? "Open this category's folder  \u00b7  G or 0" : "The Data Manager has no folder of its own"; onClicked: places.hub.openCategoryFolder() }
    Place { objectName: "notesButton"; icon: "\ud83d\udcdd"; ink: Theme.star; text: places.hub.notesLabel
            hint: "Open this category's notes  \u00b7  ."; onClicked: places.hub.openNotes() }
    Place { objectName: "settingsButton"; visible: places.hub.hasSettings || places.inData; icon: "\u2699"; ink: Theme.muted; text: places.hub.settingsLabel || "Settings"
            hint: places.inData ? "Where your data lives: all places, groups, locations and transports" : "This category's settings"; onClicked: places.inData ? places.hub.placeList.setUp() : places.hub.openSettings(places.hub.primaryKey) }
}
