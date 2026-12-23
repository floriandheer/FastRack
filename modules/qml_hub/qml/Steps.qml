import QtQuick

// A project's progress: bar, checklist (click ticks), and the next step as the primary button.
Column {
    id: box
    property var project: ({})
    signal ticked(string key, bool on)
    signal nextStep()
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
    Row {
        visible: !!box.project.nextStep
        spacing: 6
        FlatButton { width: box.width - (tick.visible ? 42 : 0); height: 34; base: Theme.green
                     text: (box.project.nextConfirm ? "Confirm " : "Next: ") + (box.project.nextStep || ""); onClicked: box.nextStep() }
        FlatButton { id: tick; visible: !!box.project.nextTickable && !box.project.nextConfirm; width: 36; height: 34; text: "\u2713"; hint: "Mark as done"
                     onHinted: t => box.hinted(t)
                     onClicked: { const s = box.project.steps.find(x => x.next); if (s) box.ticked(s.key, true) } }
    }
    Repeater {
        model: box.project.steps || []
        Rectangle {
            id: step
            required property var modelData
            property bool navigable: modelData.tickable
            property bool enabledLook: true
            property bool focused: false
            signal clicked()
            signal rightClicked()
            onClicked: box.ticked(modelData.key, !modelData.ticked)
            width: box.width; height: words.height + 6; radius: 4
            color: modelData.tickable && (area.containsMouse || focused) ? Theme.hover : "transparent"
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
                enabled: step.modelData.tickable
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onEntered: box.hinted(step.modelData.ticked ? "Click: untick this step" : "Click: mark this step as done")
                onExited: box.hinted("")
                onClicked: step.clicked()
            }
        }
    }
}
