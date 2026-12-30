import QtQuick
import QtQuick.Layouts

// The Business sections, drawn into `area` by tkqt.py: in the hub, or in a window of their own. Around them it is the hub's page:
// the title with year and company, what there is in one line, and the selected invoice in the panel on the right.
Item {
    id: page
    required property var hub
    property bool alone             // this is the page of BusinessWindow.qml
    readonly property var business: hub.business
    readonly property bool here: alone === business.apart       // else they are in the other one
    readonly property Item side: here && business.active === "outgoing" ? panel : null
    onHereChanged: take()
    signal touched()
    signal leaving()
    property Item fallback          // the hub's own keys, for what a widget here doesn't use
    readonly property bool typing: !!Window.activeFocusItem && Window.activeFocusItem.cursorPosition !== undefined
    Keys.forwardTo: typing || !fallback ? [] : [fallback]
    Keys.onEscapePressed: leaving()
    function move(dx, dy) { if (!here) return; if (dx) business.step(dx); else business.focusList() }
    function activate() { if (here) business.focusList(); else business.front() }
    function refresh() { business.reload() }
    function search() { business.front(); business.focusSearch() }
    Connections {
        target: page.business
        enabled: page.here
        function onMenuAsked() { if (!page.side) return; panel.pointer = mouse.point.scenePosition; panel.openMore(true) }
    }
    HoverHandler { id: mouse }

    RowLayout {
        id: heading
        anchors { left: parent.left; right: panel.left; leftMargin: 20; rightMargin: 20 }
        y: 12; height: 30; spacing: 8
        readonly property bool small: width < 900
        Text { text: page.here ? page.business.title : "Business"; color: Theme.fg; font { pixelSize: 22; bold: true } }
        Places { visible: !page.alone; hub: page.hub; compact: heading.small }
        Text { objectName: "businessSays"; Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.PlainText; text: page.here ? page.business.says : ""; color: Theme.muted; font.pixelSize: 13 }
        FlatButton { visible: page.here && page.business.hasClients; text: "Clients"; onClicked: page.business.clients() }
        Pick { objectName: "businessYear"; visible: page.here; Layout.preferredWidth: 84; model: page.business.years; value: page.business.year; onPicked: text => page.business.setYear(text) }
        Pick { objectName: "businessCompany"; visible: page.here; Layout.preferredWidth: 130; model: page.business.companies; value: page.business.company; onPicked: text => page.business.setCompany(text) }
        FlatButton { objectName: "businessPop"; visible: page.here; text: page.alone ? "Put back" : "Pop out"; hint: page.alone ? "Back into FastRack (Ctrl+D)" : "In a window of its own (Ctrl+D)"
                     onHinted: t => page.hub.set_hint(t); onClicked: page.business.popOut() }
    }
    Item {
        id: area
        anchors { left: parent.left; right: panel.left; top: parent.top; bottom: parent.bottom; topMargin: 52 }
        clip: true
        onWidthChanged: Qt.callLater(page.fit)
        onHeightChanged: Qt.callLater(page.fit)
    }
    InvoicePanel {
        id: panel
        objectName: "invoicePanel"
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: page.side ? implicitWidth : 0
        visible: width > 0
        open: !page.hub.tracker.detailsCollapsed
        roomy: page.width > 760             // else the list needs the room more
        hub: page.hub; source: page.business
        onKeysFree: page.touched()
    }
    Column {
        objectName: "businessElsewhere"
        visible: !page.here
        anchors.centerIn: area
        spacing: 14
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Business is in its own window"; color: Theme.muted; font.pixelSize: 13 }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 8
            FlatButton { text: "Show it"; onClicked: page.business.front() }
            FlatButton { text: "Put it back here"; onClicked: page.business.popOut() }
        }
    }
    function fit() { if (here && area.width > 50 && area.height > 50) business.resize(area.width, area.height) }
    function take() { if (here) { business.show(area); fit() } }
    Component.onCompleted: take()
    Component.onDestruction: if (here) business.hide()
    TapHandler { onPressedChanged: if (pressed) page.touched() }
}
