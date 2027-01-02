import QtQuick

// The selected dataset or device, on every page of the Data Manager.
InfoPanel {
    id: panel
    readonly property var map: hub.dataMap
    property bool devices: false            // the Hardware page: only a device counts
    open: !hub.tracker.detailsCollapsed
    source: map
    heading: devices ? "SELECTED DEVICE" : "SELECTED DATASET"; nothing: devices ? "Select a device in the list" : "Select a dataset in the list"
    chosen: !!p.key && (!devices || !!p.device); about: p.sub || ""
    footHeight: chosen ? Math.max(170, Math.min(320, height * 0.36)) : 0
    foot: NoteBox {
        id: note
        objectName: "dataNote"
        anchors { fill: parent; margins: 12; leftMargin: 14; rightMargin: 4; bottomMargin: 14 }
        hub: panel.hub
        target: panel.chosen ? panel.p.key : ""; note: panel.p.notes || ""
        invite: "Write down what you would forget."
        keep: (key, text, base) => panel.map.saveNote(key, text, base)
        onEscaped: panel.keysFree()
    }
    function writeNote() { note.write() }
    Heading { visible: copied.count > 0; text: "LAST COPIED" }
    Repeater { id: copied; model: panel.p.copied || []
        Item { id: copy; required property var modelData; width: 294; height: 22
            Text { width: parent.width - when.width - 10; elide: Text.ElideRight; textFormat: Text.PlainText; text: copy.modelData.text
                   color: copy.modelData.site && siteArea.containsMouse ? Theme.accent : Theme.fg; font.pixelSize: 13
                   MouseArea { id: siteArea; anchors.fill: parent; enabled: !!copy.modelData.site; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: panel.map.do("site:" + copy.modelData.site) } }
            Text { id: when; x: copy.modelData.text ? parent.width - width : 0; text: copy.modelData.when; textFormat: Text.PlainText
                   color: copied.count === 1 ? Theme[panel.p.state.tone] : Theme.muted; font.pixelSize: 13 } } }
    Text { visible: copied.count > 0 && text !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.p.state ? panel.p.state.hint : ""; color: Theme.muted; font.pixelSize: 12 }
    Heading { visible: !panel.p.device && !panel.p.watched || (panel.p.places || []).length > 0; text: "WHERE IT LIVES" }
    Text { visible: !panel.p.device && !panel.p.watched && !(panel.p.places || []).length; text: "Not written down yet: the gear beside the title, then a cell in its row."; color: Theme.muted; font.pixelSize: 12 }
    Repeater { model: panel.p.places || []
        Column { id: place; required property var modelData; width: 294; spacing: 2
            FlatButton { width: parent.width; alignLeft: true; icon: place.modelData.icon; text: place.modelData.name + "  \u00b7  " + place.modelData.role; ink: Theme.ink(place.modelData.color); onClicked: panel.map.editPlace(panel.p.key, place.modelData.key) }
            PathRow { visible: !!place.modelData.path; label: ""; path: place.modelData.path; onClicked: panel.map.open(path); onRightClicked: panel.hub.copy(path) }
            Text { visible: !!place.modelData.notes; x: 4; width: parent.width - 8; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: place.modelData.notes; color: Theme.muted; font.pixelSize: 12 } } }
    Column {
        readonly property var f: panel.p.files || ({})
        id: files
        visible: f.text !== undefined
        width: parent.width; spacing: 5
        Heading { text: panel.p.device ? "FILES" : "PIPELINE FILES" }
        PathRow { visible: !!files.f.path; label: ""; path: files.f.path || ""; onClicked: panel.map.open(path); onRightClicked: panel.hub.copy(path) }
        Repeater { model: files.f.entries || []
            Rectangle { id: file; required property var modelData; width: 294; height: 24; radius: 4; color: fileArea.containsMouse ? Theme.hover : "transparent"
                Text { x: 4; width: parent.width - 70; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; textFormat: Text.PlainText; text: file.modelData.text; color: Theme.fg; font.pixelSize: 12 }
                Text { anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter } text: file.modelData.size; color: Theme.muted; font.pixelSize: 11 }
                MouseArea { id: fileArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: file.modelData.show ? panel.map.show(file.modelData.path) : panel.map.open(file.modelData.path) } } }
        Text { visible: !!files.f.text; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: files.f.text || ""; color: Theme.muted; font.pixelSize: 12 }
        Row { spacing: 6
            FlatButton { visible: !!files.f.create; text: "+ Create folder"; onClicked: panel.map.createFolder() }
            FlatButton { visible: !!files.f.add; text: "+ Files"; onClicked: panel.map.addFiles(false) }
            FlatButton { visible: !!files.f.add; text: "+ Folder"; onClicked: panel.map.addFiles(true) } }
    }
    Heading { visible: (panel.p.devices || []).length > 0; text: "DEVICES THAT WORK WITH IT" }
    Repeater { model: panel.p.devices || []
        FlatButton { required property var modelData; width: 294; alignLeft: true; icon: modelData.icon; text: modelData.text; hint: modelData.path; onHinted: t => panel.hub.set_hint(t); onClicked: panel.map.open(modelData.path) } }
    Heading { visible: (panel.p.gaps || []).length > 0; text: "SETUP GAPS" }
    Repeater { model: panel.p.gaps || []
        Text { required property string modelData; width: 294; wrapMode: Text.Wrap; text: "\u26a0  " + modelData; color: Theme.warning; font.pixelSize: 12 } }
}
