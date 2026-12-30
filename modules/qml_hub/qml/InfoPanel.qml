import QtQuick
import QtQuick.Controls

// The panel on the right, the same for a project, a dataset and a sandbox file: name, green button, usual actions, More, and
// then what the page puts in it. `source` is the page's controller: its details (see panel.py) and do(command).
NavPanel {
    id: panel
    required property var hub
    required property var source
    readonly property var p: source.details
    property string heading
    property string nothing                 // what it says when nothing is selected
    property bool chosen: false             // something is
    property string about                   // under the name
    property bool starred: false
    property bool canStar: false
    property var moreRows: p.more || []
    default property alias rest: body.data
    function openMore(atMouse) {
        if (!chosen) return
        if (atMouse) { menu.openAt(pointer.x, pointer.y); return }
        const at = open ? buttons.mapToItem(null, 0, 78) : Qt.point(Window.width / 2 - 135, Window.height / 4)
        menu.openAt(at.x, at.y)
    }
    property point pointer                  // where the right-click was, in the window
    signal keysFree()                       // the menu closed
    onPChanged: repair()
    onFoldAsked: hub.tracker.setSetting("details_collapsed", open)
    onHinted: text => hub.set_hint(text)

    Heading { text: panel.heading; topPadding: 0 }
    Text { visible: !panel.chosen; width: parent.width; wrapMode: Text.Wrap; text: panel.nothing; color: Theme.muted; font.pixelSize: 13 }
    Column {
        visible: panel.chosen
        width: parent.width
        spacing: 10
        Item {
            width: parent.width; height: name.height
            Glyph { id: mark; visible: text !== ""; y: 1; text: panel.p.icon || ""; size: 18 }
            Text { id: name; x: mark.visible ? mark.width + 8 : 0; width: parent.width - x - (star.visible ? 30 : 0); wrapMode: Text.WrapAtWordBoundaryOrAnywhere; textFormat: Text.PlainText
                   text: panel.p.name || ""; color: Theme.fg; font { pixelSize: 18; bold: true } }
            Text {
                id: star
                objectName: "panelStar"
                visible: panel.canStar
                anchors.right: parent.right
                text: panel.starred ? "\u2605" : "\u2606"; color: panel.starred ? Theme.star : Theme.off; font.pixelSize: 18
                MouseArea { anchors { fill: parent; margins: -6 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onEntered: panel.hub.set_hint("Starred projects stay on the Overview (F)"); onExited: panel.hub.set_hint(""); onClicked: panel.source.do("star") }
            }
        }
        Text { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.about; color: Theme.muted; font.pixelSize: 13 }
        PanelButtons {
            id: buttons
            width: parent.width
            p: panel.p
            onPressed: (command, other) => panel.source.do(command, other)
            onMoreAsked: panel.openMore(false)
            onHinted: t => panel.hub.set_hint(t)
        }
        Column { id: body; width: parent.width; spacing: 10 }
    }
    MoreMenu {
        id: menu
        parent: Overlay.overlay
        onHinted: t => panel.hub.set_hint(t)
        onChosen: (command, other) => panel.source.do(command, other)
        onClosedAgain: panel.keysFree()
    }
    onMoreRowsChanged: menu.fill(moreRows)
    Component.onCompleted: menu.fill(moreRows)
}
