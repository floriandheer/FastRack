import QtQuick
import QtQuick.Controls

Flickable {
    id: item
    property var w
    property color fill
    property int ring: 0
    property color ringColor
    property bool hand: false
    property Item holder: contentItem
    property var shapes: []             // a badge: circles and text
    Repeater {
        model: item.shapes
        Rectangle {
            id: shape
            required property var modelData
            x: modelData.x; y: modelData.y; width: modelData.width; height: modelData.height; radius: height / 2
            color: modelData.text ? "transparent" : modelData.fill
            Text { anchors.centerIn: parent; visible: text !== ""; text: shape.modelData.text; color: shape.modelData.fill || Theme.fg
                   font { family: "Segoe UI"; pixelSize: shape.modelData.size || 13; bold: shape.modelData.bold || false } }
        }
    }
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    flickableDirection: Flickable.VerticalFlick
    ScrollBar.vertical: ScrollBar {}
    // Keep the field with the keyboard in view.
    readonly property Item focused: Window.activeFocusItem
    onFocusedChanged: {
        let p = focused
        while (p && p !== contentItem) p = p.parent
        if (!p || !focused) return
        const y = focused.mapToItem(contentItem, 0, 0).y
        if (y < contentY) contentY = Math.max(0, y - 12)
        else if (y + focused.height > contentY + height) contentY = Math.min(contentHeight - height, y + focused.height - height + 12)
    }
}
