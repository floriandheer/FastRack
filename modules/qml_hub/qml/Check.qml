import QtQuick

// A labelled checkbox; Space or Enter toggles it when it has the focus.
Item {
    id: check
    property string text
    property bool on: false
    property bool locked: false
    property bool circle: false
    signal toggled(bool on)
    implicitWidth: row.implicitWidth
    implicitHeight: 30
    opacity: locked ? 0.5 : 1
    activeFocusOnTab: true
    Keys.onSpacePressed: if (!locked) toggled(!on)
    Keys.onReturnPressed: if (!locked) toggled(!on)
    Row {
        id: row
        spacing: 7
        anchors.verticalCenter: parent.verticalCenter
        Rectangle {
            width: 17; height: 17; radius: check.circle ? 9 : 4
            anchors.verticalCenter: parent.verticalCenter
            color: check.on ? Theme.primary : Theme.field
            border { width: check.activeFocus ? 2 : 1; color: check.activeFocus ? Theme.accent : Theme.line }
            Text { anchors.centerIn: parent; text: check.on ? "\u2713" : ""; color: "white"; font { pixelSize: 12; bold: true } }
        }
        Text { anchors.verticalCenter: parent.verticalCenter; text: check.text; color: Theme.fg; font { family: "Segoe UI"; pixelSize: 13 } }
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; enabled: !check.locked; onClicked: { check.forceActiveFocus(); check.toggled(!check.on) } }
}
