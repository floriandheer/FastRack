import QtQuick
import QtQuick.Layouts

// The title of a place's page. It takes the room of the longest usual one, so that what is beside it (Places.qml) stays where it is
// when you go from one place to the next.
Text {
    id: title
    readonly property real column: Math.max(implicitWidth, Math.ceil(Math.max(one.advanceWidth, other.advanceWidth)) + 2)
    Layout.fillWidth: true
    Layout.preferredWidth: column; Layout.maximumWidth: column; Layout.minimumWidth: parent.width < 360 ? Math.min(implicitWidth, 60) : column
    elide: Text.ElideRight; textFormat: Text.PlainText
    color: Theme.fg
    font { pixelSize: 22; bold: true }
    TextMetrics { id: one; font: title.font; text: "Dashboard" }
    TextMetrics { id: other; font: title.font; text: "Companies" }
}
