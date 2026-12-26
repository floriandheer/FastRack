import QtQuick

// The bottom of the sidebar, on every page (dock.py): two buttons that are one switch, and the list of the chosen one above them, unless it is folded away.
Item {
    id: dock
    required property var hub
    required property real room                 // the height of the whole sidebar: the tiles need some of it too
    property real spare: 0                      // what the tiles and the tools leave free of it
    property int current: -1
    readonly property var source: hub.dock
    readonly property bool low: room < 700
    signal picked(int index)
    objectName: "dock"
    visible: source.tiles.length > 0
    width: 268
    height: visible ? buttons.y + buttons.height : 0

    PlacesBox {
        id: list
        objectName: "dockList"
        visible: dock.source.chosen !== ""
        title: dock.source.title; rows: dock.source.rows; active: dock.source.active; current: dock.current
        rowHeight: 30           // low: nine rows of Business leave the tools above them in view
        height: Math.min(full, Math.max(92, Math.max(dock.room * 0.55, dock.spare) - buttons.height - 8))
        onHinted: text => dock.hub.set_hint(text)
        onPicked: index => { dock.picked(index); dock.source.open(index, false) }
    }
    SwitchBar {
        id: buttons
        y: list.visible ? list.height + 8 : 0
        width: parent.width; low: dock.low
        tiles: dock.source.tiles; chosen: dock.source.chosen
        onHinted: tile => dock.hub.set_hint(!tile ? "" : dock.source.chosen === tile.key ? "Fold its list away" : "Shortcut: " + tile.shortcut)
        onPressed: (key, right) => right ? dock.source.openSettings(key) : dock.source.press(key)
    }
}
