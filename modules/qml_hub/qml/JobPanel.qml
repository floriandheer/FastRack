import QtQuick
import QtQuick.Controls

// One job, over the bar at the bottom: everything it said, and what can be done with it.
Popup {
    id: panel
    required property var hub
    property real above: 36             // the height of the bar
    readonly property var jobs: hub.jobs
    readonly property var job: jobs.current
    readonly property string state_: job ? job.state : ""
    readonly property bool running: state_ === "running" || state_ === "stopping"
    // The last one is the green one, if there is one: what you most likely want now.
    readonly property var buttons: !job ? [] : [["copy", "Copy output"]].concat(
        job.hasWindow ? [["window", "Open its window"]] : [], state_ === "running" ? [["stop", "Stop"]] : running ? [] : [["again", "Run again"]],
        job.address ? [["browser", "Open in the browser"]] : [], job.next ? [["next", job.next]] : [])
    readonly property bool green: !!job && (!!job.address || !!job.next || state_ === "failed" || state_ === "stopped")
    property int choice: -1
    property double closedAt: 0
    property double changedAt: 0        // when the job in it got other buttons
    property var shownJob: null
    property var closedJob: null
    signal closedAgain()

    function press(what) {
        if (what === "stop") jobs.stop(job.id)
        else if (what === "again") { if (Date.now() - changedAt > 500) jobs.again(job.id) }     // else it was meant for Stop, which was there
        else if (what === "copy") jobs.copy(job.id)
        else if (what === "browser") jobs.openAddress(job.id)
        else if (what === "next") { const id = job.id; close(); jobs.follow(id) }
        else { const id = job.id; close(); jobs.openWindow(id) }
    }
    function start() {
        if (job === shownJob) changedAt = Date.now()
        shownJob = job
        choice = green ? buttons.length - 1 : -1
    }
    function toggle() { if (opened) close(); else if (job !== closedJob || Date.now() - closedAt > 250) open() }      // else the click that closed it was on its own chip
    function clock(seconds) { const s = Math.max(0, Math.round(seconds)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0") }

    parent: Overlay.overlay
    x: 20; y: parent ? parent.height - above - height - 6 : 0
    width: Math.min(820, parent ? parent.width - 40 : 820); height: Math.min(440, parent ? parent.height - above - 70 : 440)
    padding: 16
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { color: Theme.card; radius: 8; border.color: panel.state_ === "failed" ? Theme.error : Theme.line }
    onOpened: { jobs.looking(true); start(); body.forceActiveFocus() }
    onClosed: { closedAt = Date.now(); closedJob = job; shownJob = null; jobs.looking(false); closedAgain() }
    onJobChanged: Qt.callLater(start)       // once its other properties fit the new job
    onState_Changed: Qt.callLater(start)

    contentItem: Item {
        id: body
        focus: true
        Keys.onPressed: event => {
            const all = panel.buttons.length
            event.accepted = true
            switch (event.key) {
                case Qt.Key_Left: panel.choice = panel.choice < 0 ? all - 1 : Math.max(0, panel.choice - 1); break
                case Qt.Key_Right: panel.choice = panel.choice < 0 ? 0 : Math.min(all - 1, panel.choice + 1); break
                case Qt.Key_Return: case Qt.Key_Enter: if (panel.choice >= 0 && panel.choice < all) panel.press(panel.buttons[panel.choice][0]); break
                case Qt.Key_Up: view.step(-48); break
                case Qt.Key_Down: view.step(48); break
                case Qt.Key_PageUp: view.step(-view.height); break
                case Qt.Key_PageDown: view.step(view.height); break
                case Qt.Key_Home: view.step(-view.contentHeight); break
                case Qt.Key_End: view.step(view.contentHeight); break
                case Qt.Key_J: case Qt.Key_Tab: panel.jobs.step(1); break
                case Qt.Key_Backtab: panel.jobs.step(-1); break
                default: event.accepted = false
            }
        }
        Glyph { id: mark; y: 2; text: panel.job ? panel.job.icon : ""; color: panel.job ? Theme.tint(panel.job.color) : Theme.fg; size: 18 }
        Text {
            id: title
            anchors { left: mark.right; leftMargin: 8; right: steps.left; rightMargin: 12 }
            elide: Text.ElideRight; textFormat: Text.PlainText
            text: panel.job ? panel.job.name + (panel.job.about ? " \u00b7 " + panel.job.about : "") : ""; color: Theme.fg; font { pixelSize: 18; bold: true }
        }
        Row {
            id: steps
            visible: panel.jobs.count > 1
            anchors.right: parent.right
            spacing: 6
            FlatButton { width: 30; height: 26; text: "\u2039"; enabledLook: panel.jobs.place > 1; onClicked: panel.jobs.step(-1) }
            Text { anchors.verticalCenter: parent.verticalCenter; text: panel.jobs.place + " of " + panel.jobs.count; color: Theme.muted; font.pixelSize: 12 }
            FlatButton { width: 30; height: 26; text: "\u203a"; enabledLook: panel.jobs.place < panel.jobs.count; onClicked: panel.jobs.step(1) }
        }
        Text {
            id: about
            property double now: Date.now()
            readonly property string how: !panel.job ? "" : panel.running
                ? "Running for " + panel.clock((now - panel.job.started) / 1000)
                : ({done: "Done", attention: "Done", failed: "Failed", stopped: "Stopped"})[panel.state_] + " after " + panel.clock(panel.job.took)
            anchors { left: parent.left; right: parent.right; top: title.bottom; topMargin: 4 }
            wrapMode: Text.Wrap; textFormat: Text.PlainText; maximumLineCount: 4; elide: Text.ElideRight
            text: how + (panel.job && panel.job.text && panel.job.text !== "Stopped" ? "  \u00b7  " + panel.job.text : "")
            color: ({failed: Theme.error, attention: Theme.warning, done: Theme.good})[panel.state_] || Theme.muted; font.pixelSize: 13
            Timer { interval: 1000; repeat: true; triggeredOnStart: true; running: panel.visible && panel.running; onTriggered: about.now = Date.now() }
        }
        Rectangle { anchors { fill: view; margins: -8 } color: Theme.bg; radius: 5 }
        LogView {
            id: view
            anchors { left: parent.left; right: parent.right; top: about.bottom; bottom: actions.top; leftMargin: 8; rightMargin: 8; topMargin: 18; bottomMargin: 20 }
            model: panel.job ? panel.job.log : null
            Text { visible: view.count === 0; text: panel.running ? "Nothing said yet" : "It said nothing"; color: Theme.muted; font.pixelSize: 12 }
        }
        Row {
            id: actions
            anchors { right: parent.right; bottom: parent.bottom }
            spacing: 8
            Repeater {
                model: panel.buttons
                FlatButton {
                    required property var modelData
                    required property int index
                    text: modelData[1]; focused: panel.choice === index
                    base: panel.green && index === panel.buttons.length - 1 ? Theme.green : Theme.button
                    onClicked: panel.press(modelData[0])
                }
            }
        }
    }
}
