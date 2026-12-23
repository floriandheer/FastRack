import QtQuick
import QtQuick.Window

// An emoji in one flat colour (glyphs.py).
Image {
    property string text
    property color color: Theme.fg
    property int size: 16
    width: Math.round(size * 1.3); height: width
    sourceSize: Qt.size(Math.round(width * Screen.devicePixelRatio), Math.round(width * Screen.devicePixelRatio))
    source: text ? "image://glyph/" + color.toString().slice(-6) + "/" + encodeURIComponent(text) : ""
}
