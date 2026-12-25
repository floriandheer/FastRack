import QtQuick
import QtQuick.Window

// An emoji in one flat colour (glyphs.py).
Item {
    id: glyph
    property string text
    property color color: Theme.fg
    property int size: 16
    // Not the Image itself: a layout gives that the size of its picture, which on a screen of 150 or 200% is larger, which asks for a
    // larger picture, and so on until the memory is full.
    readonly property int side: Math.round(size * 1.3)
    implicitWidth: side; implicitHeight: side
    width: side; height: side
    Image {
        anchors.fill: parent
        sourceSize: Qt.size(Math.round(glyph.side * Screen.devicePixelRatio), Math.round(glyph.side * Screen.devicePixelRatio))
        source: glyph.text ? "image://glyph/" + glyph.color.toString().slice(-6) + "/" + encodeURIComponent(glyph.text) : ""
    }
}
