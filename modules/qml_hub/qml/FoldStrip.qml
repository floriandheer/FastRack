import QtQuick

// The narrow edge of a side panel that folds it and opens it again, the same on both sides: a click anywhere on it. Its arrow is at `at`.
Item {
    id: strip
    required property bool open
    required property bool atLeft           // of the panel, and so of the window
    required property string what
    property real at
    readonly property bool hovered: area.containsMouse
    signal clicked()
    signal hinted(string text)
    width: 18
    Rectangle { anchors { fill: parent; margins: 3 } radius: 7; color: strip.hovered ? Theme.hover : "transparent" }
    Text { objectName: strip.objectName + "Arrow"; anchors.horizontalCenter: parent.horizontalCenter; y: strip.at - height / 2; text: strip.open === strip.atLeft ? "\u2039" : "\u203a"
           color: strip.hovered ? Theme.accent : Theme.muted; font { pixelSize: 18; bold: true } }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onEntered: strip.hinted((strip.open ? "Fold away " : "Show ") + strip.what); onExited: strip.hinted(""); onClicked: strip.clicked() }
}
