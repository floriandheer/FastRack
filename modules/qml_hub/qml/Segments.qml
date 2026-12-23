import QtQuick

// One filter: a few choices in one strip, of which exactly one is on. "all" is the choice that leaves nothing out, so it
// is grey when it is on; blue always means that this filter narrows the list.
Rectangle {
    id: strip
    property var options: []        // [key, label, hint] each
    property string value
    signal picked(string key)
    signal hinted(string text)

    implicitWidth: row.width + 4
    implicitHeight: 30
    radius: 6
    color: Theme.raised
    border.color: Theme.line

    Row {
        id: row
        x: 2; y: 2
        Repeater {
            model: strip.options
            Rectangle {
                id: segment
                required property var modelData
                readonly property bool on: strip.value === modelData[0]
                objectName: "segment-" + modelData[0]
                width: label.implicitWidth + 24; height: strip.height - 4
                radius: 4
                color: on ? modelData[0] === "all" ? Theme.line : Theme.primary : area.containsMouse ? Theme.hover : "transparent"
                Behavior on color { ColorAnimation { duration: 90 } }
                Text {
                    id: label
                    anchors.centerIn: parent
                    text: segment.modelData[1]; textFormat: Text.PlainText
                    color: segment.on && segment.modelData[0] !== "all" ? Theme.on(Theme.primary) : segment.on || area.containsMouse ? Theme.fg : Theme.muted
                    font { family: "Segoe UI"; pixelSize: 13 }
                }
                MouseArea {
                    id: area
                    anchors.fill: parent
                    hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: strip.hinted(segment.modelData[2] || "")
                    onExited: strip.hinted("")
                    onClicked: if (!segment.on) strip.picked(segment.modelData[0])
                }
            }
        }
    }
}
