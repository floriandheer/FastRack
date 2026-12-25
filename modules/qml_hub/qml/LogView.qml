import QtQuick
import QtQuick.Controls

// A log, with the time of each line. It follows the last line, unless you scrolled up.
ListView {
    id: view
    property bool follow: true
    function step(dy) { cancelFlick(); contentY = Math.max(originY, Math.min(originY + contentHeight - height, contentY + dy)); follow = atYEnd }
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { onPressedChanged: if (!pressed) view.follow = view.atYEnd }
    onMovementEnded: follow = atYEnd
    onModelChanged: { follow = true; Qt.callLater(positionViewAtEnd) }
    onCountChanged: if (follow) Qt.callLater(positionViewAtEnd)
    delegate: Item {
        id: entry
        required property string time
        required property string line
        required property string kind
        width: ListView.view.width - 20; height: message.height
        Text { text: "[" + entry.time + "]"; color: Theme.muted; font: message.font }
        Text {
            id: message
            x: 78; width: parent.width - 78; wrapMode: Text.Wrap; textFormat: Text.PlainText
            text: Theme.keys(entry.line)
            color: ({success: Theme.good, warning: Theme.warning, error: Theme.error})[entry.kind] || Theme.fg
            font { family: Theme.mono; pixelSize: 12 }
        }
    }
}
