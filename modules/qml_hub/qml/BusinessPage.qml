import QtQuick

// Business still runs in its own (Tk) window.
Item {
    id: page
    required property var hub
    signal touched()
    function move(dx, dy) {}
    function activate() { hub.openBusiness() }
    Column {
        anchors.centerIn: parent
        spacing: 16
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Business"; color: Theme.fg; font { pixelSize: 24; bold: true } }
        Text { text: "Invoices, bookkeeping and contacts open in their own window."; color: Theme.muted; font.pixelSize: 14 }
        FlatButton { anchors.horizontalCenter: parent.horizontalCenter; width: 220; height: 40; base: Theme.green; text: "Open Business"; onClicked: page.hub.openBusiness() }
    }
}
