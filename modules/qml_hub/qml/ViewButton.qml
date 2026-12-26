import QtQuick

// Switches between the grid and the list. Its icon is the view a press gives.
FlatButton {
    id: button
    objectName: "viewButton"
    required property var hub
    required property bool gridView
    readonly property string says: gridView ? "Show as a list (T)" : "Show as a grid (T)"
    property bool told: false
    icon: gridView ? "list" : "grid"
    size: 16
    implicitWidth: implicitHeight          // a square
    hint: says
    onHinted: t => { told = t !== ""; hub.set_hint(t) }
    onSaysChanged: if (told) hub.set_hint(says)         // the mouse is still on it
}
