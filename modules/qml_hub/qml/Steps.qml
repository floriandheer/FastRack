import QtQuick

// A project's progress: bar and checklist. The sign before a step ticks it, its name opens its folder or tool.
// By keyboard: Enter on a step does what its name does, Shift+Enter ticks it.
Column {
    id: box
    property var project: ({})
    signal ticked(string key, bool on)
    signal opened(string key)
    signal hinted(string text)
    spacing: 8
    visible: (project.steps || []).length > 0
    Heading { text: "PROGRESS   " + box.project.done + " of " + box.project.required }
    Rectangle {
        width: parent.width; height: 4; radius: 2; color: Theme.line
        Rectangle {
            height: 4; radius: 2; color: Theme.good
            width: parent.width * (box.project.required ? Math.min(1, box.project.done / box.project.required) : 0)
            Behavior on width { NumberAnimation { duration: 160 } }
        }
    }
    Repeater {
        model: box.project.steps || []
        Rectangle {
            id: step
            required property var modelData
            property bool navigable: modelData.tickable || modelData.opens
            property bool enabledLook: true
            property bool focused: false
            signal clicked()
            signal rightClicked()
            readonly property string tickHint: modelData.tickable ? modelData.ticked ? "untick this step" : "mark this step as done" : ""
            function tick() { if (modelData.tickable) box.ticked(modelData.key, !modelData.ticked) }
            onClicked: modelData.opens ? box.opened(modelData.key) : tick()
            onRightClicked: tick()
            width: box.width; height: words.height + 6; radius: 4
            color: navigable && (area.containsMouse || focused) ? Theme.hover : "transparent"
            border { width: focused ? 2 : 0; color: Theme.accent }
            Text { x: 3; y: 3; text: step.modelData.mark; color: Theme.ink(step.modelData.color); font.pixelSize: 13 }
            Column {
                id: words
                x: 24; y: 3; width: parent.width - 28
                Text { width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: step.modelData.name; color: Theme.ink(step.modelData.nameColor); font { pixelSize: 13; bold: step.modelData.next } }
                Text { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: step.modelData.note; color: Theme.dim; font.pixelSize: 12 }
            }
            MouseArea {
                id: area
                anchors.fill: parent
                enabled: step.navigable
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onEntered: box.hinted(!step.modelData.opens ? "Click: " + step.tickHint : "Click: open its folder or tool" + (step.tickHint ? "  \u00b7  Click its sign: " + step.tickHint : ""))
                onExited: box.hinted("")
                onClicked: m => m.button === Qt.RightButton || m.x < 22 && step.modelData.tickable ? step.tick() : step.clicked()
            }
        }
    }
}
