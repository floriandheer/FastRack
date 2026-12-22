import QtQuick

Rectangle {
    id: button
    property string text
    property bool on: false
    property color base: "#262c36"
    signal clicked()

    implicitWidth: label.implicitWidth + 24
    implicitHeight: 30
    radius: 5
    color: on ? "#1f6feb" : area.containsMouse ? Qt.lighter(base, 1.25) : base
    Behavior on color { ColorAnimation { duration: 90 } }

    Text {
        id: label
        anchors.centerIn: parent
        text: button.text
        color: "#f0f6fc"
        font { family: "Segoe UI"; pixelSize: 13 }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
}
