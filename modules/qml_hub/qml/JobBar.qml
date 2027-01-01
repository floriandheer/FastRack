import QtQuick

// The jobs in the bar at the bottom (jobs.py): how far each one is, and how it ended. A click shows what it says.
Row {
    id: bar
    required property var hub
    property real room: 500             // for all of them together
    readonly property var shown: hub.jobs.shown
    readonly property real most: Math.max(80, Math.min(420, (room - (shown.length - 1) * spacing) / Math.max(1, shown.length)))
    spacing: 6
    Repeater {
        model: bar.shown
        Rectangle {
            id: chip
            required property var modelData
            readonly property var job: modelData
            readonly property bool running: job.state === "running" || job.state === "stopping"
            readonly property bool looks: job.state === "failed" || job.state === "attention"       // for you to look at
            readonly property color tone: ({failed: Theme.error, attention: Theme.warning, done: Theme.good})[job.state] || (job.address ? Theme.good : Theme.muted)
            readonly property string sign: ({failed: "!", attention: "!", done: "\u2713"})[job.state] || (job.address ? "\u25cf" : "")
            readonly property real tail: 34 + (next.visible ? next.width + 8 : 0)       // the cross, and the button for what comes next
            readonly property real most: bar.shown.length === 1 ? Math.min(Math.max(bar.most, bar.room), bar.most + tail - 34) : bar.most
            readonly property real free: most - name.x - tail
            readonly property real wanted: words.text ? 10 + says.advanceWidth + 2 : 0      // for the words after the name
            objectName: "job"
            width: Math.min(most, name.x + name.width + wanted + tail)
            height: 26; radius: 5; clip: true
            color: area.containsMouse ? Theme.lit(Theme.button) : Theme.button
            border { width: looks ? 1 : 0; color: tone }
            Glyph { id: mark; x: 9; anchors.verticalCenter: parent.verticalCenter; text: chip.job.icon; color: Theme.tint(chip.job.color); size: 13 }
            Text {
                id: name
                x: mark.x + mark.width + 6; anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, words.text ? Math.max(chip.free * 0.5, chip.free - chip.wanted) : chip.free)
                elide: Text.ElideRight; textFormat: Text.PlainText
                text: chip.job.name + (chip.job.about ? " \u00b7 " + chip.job.about : ""); color: Theme.fg; font.pixelSize: 12
            }
            Text {
                id: words
                anchors { left: name.right; leftMargin: 10; right: parent.right; rightMargin: chip.tail - 8; verticalCenter: parent.verticalCenter }
                elide: Text.ElideRight; textFormat: Text.PlainText
                text: [chip.sign, chip.job.text].filter(x => x).join(" "); color: chip.tone; font.pixelSize: 12
            }
            TextMetrics { id: says; font: words.font; text: words.text }
            Rectangle {
                readonly property bool moving: chip.running && !chip.job.address && chip.job.part < 0
                id: line
                visible: chip.running && !chip.job.address
                y: parent.height - 2; height: 2; color: Theme.accent
                width: moving ? parent.width / 4 : parent.width * chip.job.part
                Behavior on width { enabled: !line.moving; NumberAnimation { duration: 120 } }
                NumberAnimation on x { running: line.moving && line.visible; from: -chip.width / 4; to: chip.width; duration: 1400; loops: Animation.Infinite; onStopped: line.x = 0 }
            }
            MouseArea {
                id: area
                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onEntered: bar.hub.set_hint(chip.looks ? chip.job.text : chip.job.lastLine || "Show what it says (J)")
                onExited: bar.hub.set_hint("")
                onClicked: bar.hub.jobs.show(chip.job.id)
            }
            Rectangle {
                id: next
                objectName: "jobNext"
                visible: chip.job.next !== ""
                anchors { right: parent.right; rightMargin: 28; verticalCenter: parent.verticalCenter }
                width: nextText.implicitWidth + 18; height: 20; radius: 5
                color: nextArea.containsMouse ? Theme.lit(Theme.raised) : Theme.raised       // grey: the page has the green one
                border.color: Theme.muted
                Text { id: nextText; anchors.centerIn: parent; text: chip.job.next; color: Theme.fg; font { pixelSize: 12; bold: true } }
                MouseArea {
                    id: nextArea
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: bar.hub.set_hint("Starts at once, with the settings of the last time")
                    onExited: bar.hub.set_hint("")
                    onClicked: { bar.hub.set_hint(""); bar.hub.jobs.follow(chip.job.id) }
                }
            }
            Text {
                objectName: "jobEnd"
                anchors { right: parent.right; rightMargin: 9; verticalCenter: parent.verticalCenter }
                visible: chip.job.state !== "stopping"
                text: chip.running ? "\u25a0" : "\u2715"; color: endArea.containsMouse ? Theme.fg : Theme.muted; font.pixelSize: chip.running ? 10 : 11
                MouseArea {
                    id: endArea
                    anchors { fill: parent; margins: -7 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: bar.hub.set_hint(chip.running ? "Stop " + chip.job.name : "Take it out of the bar")
                    onExited: bar.hub.set_hint("")
                    onClicked: chip.running ? bar.hub.jobs.stop(chip.job.id) : bar.hub.jobs.remove(chip.job.id)
                }
            }
        }
    }
}
