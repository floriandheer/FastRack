import QtQuick

// The top of the panel: the green button, then the usual actions with More beside the first. Always in these places.
Column {
    id: box
    property var p: ({})
    property bool more: true
    signal pressed(string command, bool other)
    signal moreAsked(Item button)
    signal hinted(string text)
    readonly property var usual: p.usual || []
    readonly property real half: (width - spacing) / 2
    spacing: 6
    component PanelAction: FlatButton {
        property var row: ({})
        icon: row.icon || ""; text: row.text || ""
        hint: (row.hint || "") + (row.other ? "  \u00b7  Right-click: " + row.other : "")
        onHinted: t => box.hinted(t)
        onClicked: box.pressed(row.command, false)
        onRightClicked: if (row.other) box.pressed(row.command, true)
    }
    PanelAction {
        objectName: "green"
        row: box.p.green || {}
        width: parent.width; height: 34
        enabledLook: !!row.command
        base: Theme.green
    }
    Row {
        spacing: box.spacing
        PanelAction { visible: box.usual.length > 0; row: box.usual[0] || {}; width: box.more ? box.half : box.width }
        FlatButton { id: moreButton; objectName: "more"; visible: box.more; width: box.usual.length ? box.half : box.width; text: "More  \u25be"; hint: "Everything you can do with it. A right-click on it in the list opens this too (Shift+Enter)"
                     onHinted: t => box.hinted(t); onClicked: box.moreAsked(moreButton) }
    }
    Flow {
        visible: box.usual.length > 1
        width: parent.width; spacing: box.spacing
        Repeater {
            model: box.usual.slice(1)
            // What deletes is red, on a line of its own under the others, which so stay where they are.
            PanelAction { required property var modelData; row: modelData; base: row.removes ? Theme.close : Theme.button; ink: row.removes ? Theme.onColor : Theme.on(base)
                          width: !row.removes && box.usual.filter(r => !r.removes).length > 2 ? box.half : box.width }
        }
    }
}
