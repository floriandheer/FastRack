import QtQuick

Rectangle {
    id: item
    property var w
    property color fill
    property int ring: 0
    property color ringColor
    property bool hand: false
    property bool live: false
    property string text
    property color ink
    property string family
    property int size: 13
    property bool bold: false
    property bool italic: false
    property string across
    property string down
    property string justify
    property int padL: 0
    property int padR: 0
    property bool wrap: false
    property bool many: false
    property bool icon: false
    color: Theme.surface(fill)
    radius: hand && fill.a > 0 ? 5 : 0
    border { width: ring; color: Theme.surface(ringColor) }
    Glyph { visible: item.icon; anchors.centerIn: parent; text: item.icon ? item.text : ""; color: words.color; size: item.size }
    Text {
        id: words
        visible: !item.icon
        clip: contentHeight > height + 1        // less room than it needs: it starts at the top, and stays inside
        anchors { fill: parent; leftMargin: item.padL + 1; rightMargin: item.padR + 1 }
        text: Theme.keys(item.text)
        textFormat: Text.PlainText
        color: Theme.over(item.fill, item.ink)
        elide: item.wrap || item.text.length < 4 || item.many ? Text.ElideNone : Text.ElideRight
        wrapMode: item.wrap ? Text.Wrap : Text.NoWrap
        horizontalAlignment: (item.wrap || item.many) && item.justify === "left" ? Text.AlignLeft : ({left: Text.AlignLeft, right: Text.AlignRight})[item.across] ?? Text.AlignHCenter
        verticalAlignment: clip ? Text.AlignTop : ({top: Text.AlignTop, bottom: Text.AlignBottom})[item.down] ?? Text.AlignVCenter
        font { family: item.family; pixelSize: item.size; bold: item.bold; italic: item.italic }
    }
    MouseArea {
        anchors.fill: parent
        enabled: item.live
        visible: enabled
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: item.hand ? Qt.PointingHandCursor : Qt.ArrowCursor
        onEntered: item.w.event_("<Enter>")
        onExited: item.w.event_("<Leave>")
        onClicked: mouse => item.w.event_(mouse.button === Qt.RightButton ? "<Button-3>" : "<Button-1>", mouse.x, mouse.y)
        onDoubleClicked: mouse => item.w.event_("<Double-1>", mouse.x, mouse.y)
    }
}
