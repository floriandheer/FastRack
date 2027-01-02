import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    required property var hub

    property string panel: "categories"         // categories, tools, content or side: what the arrow keys move in
    property string lastLeft: "categories"
    property var glance: null                   // the row of the list the keyboard is at, when that has no page in the hub (GlancePage.qml)
    readonly property bool glancing: glance !== null && panel === "tools" && !working
    readonly property string place: hub.primaryKey
    onPlaceChanged: { tool = 0; glance = null }
    property int tool: 0                        // a row of the list beside the strip: a tool, or a page of Business or the Data Manager
    readonly property int listed: hub.tools.length + hub.placeList.rows.length      // never both
    readonly property bool listOpen: !hub.placeList.folded
    onListedChanged: settle()
    function settle() {
        const all = hub.tools.length + hub.placeList.rows.length
        tool = Math.max(0, Math.min(tool, all - 1))
        if (all) return
        lastLeft = "categories"                 // A can't go back to an empty list
        if (panel === "tools") panel = "categories"
    }
    property var decks: []                      // the open pop-outs: QML removes a window that nothing refers to
    property var toolWindows: []                // the tools in a window of their own, for the same reason
    readonly property bool sideOpen: !hub.tracker.detailsCollapsed
    onListOpenChanged: projects.glide()
    onSideOpenChanged: { projects.glide(); if (sideOpen) return; if (panel === "side") enter("content"); else home() }       // also out of its note
    readonly property bool creating: hub.creation.active
    readonly property bool working: hub.frames.current !== null     // a tool is open in place of the page
    readonly property Item page: hub.view === "projects" ? projects : hub.view === "overview" ? overview : extra.item
    readonly property Item side: working ? null : hub.view === "projects" || hub.view === "overview" ? details
                                 : extra.item && extra.item.side ? extra.item.side : null

    // The keys that do something here, in the bar at the bottom.
    readonly property string folds: "Q: " + (listOpen ? "fold" : "show") + " the list  \u00b7  "
    readonly property string usual: "Ctrl+K: find anything  \u00b7  WASD: panels  \u00b7  " + (side ? "Q / E: fold panels  \u00b7  " : folds) + "F1: help"
    readonly property string green: {            // what R does
        const row = side && side.chosen ? side.p.green : null
        return row && row.command ? "R: " + row.text + "  \u00b7  " : ""
    }
    readonly property string runs: {             // and in the list beside the strip, with a tool in view
        const frame = hub.frames.current
        return frame && frame.can ? "  \u00b7  R: " + frame.green : ""
    }
    readonly property string keysHere: jobPanel.opened ? "Left / Right + Enter: its buttons  \u00b7  Up / Down: scroll" + (hub.jobs.count > 1 ? "  \u00b7  J: the next job" : "") + "  \u00b7  Esc: close"
      : creating ? "Ctrl+Enter: create  \u00b7  " + (hub.creation.subtypes.length > 1 ? "Ctrl+1 to " + hub.creation.subtypes.length + ": the kind  \u00b7  " : "") + "Esc: back"
      : panel === "tools" ? "Up / Down: the next one, it shows at once  \u00b7  " + (glance ? "Enter: " + glance.button.toLowerCase()
            : hub.tools.length && hub.tools[tool] && hub.tools[tool].direct ? "Enter: run it  \u00b7  D: go into it" : "Enter: go into it") + runs
            + "  \u00b7  Left: back  \u00b7  Ctrl+K: find anything  \u00b7  F1: help"
      : working ? (toolPage.item ? toolPage.item.keysHere + "  \u00b7  " : "") + "Ctrl+K: find anything  \u00b7  F1: help"
      : (hub.backLabel ? "Backspace: back to " + hub.backLabel + "  \u00b7  " : "")
        + (hub.passingWith && panel === "categories" ? "Still with " + hub.passingWith + "  \u00b7  D: go into " + hub.title + "  \u00b7  " : "") + green + (
        hub.view === "projects" ? "Arrows + Enter: select and open  \u00b7  Shift+Enter: more  \u00b7  F: star  \u00b7  T: list or grid  \u00b7  / : search  \u00b7  " + usual
        : hub.view === "overview" ? "Arrows: project and category  \u00b7  Enter: its folder  \u00b7  Shift+Enter: more  \u00b7  F: star  \u00b7  " + usual
        : hub.view === "sandbox" ? "Ctrl+N: quick project  \u00b7  Arrows + Enter: select and open  \u00b7  Shift+Enter: more  \u00b7  T: list or grid  \u00b7  / : search  \u00b7  " + usual
        : hub.view === "data" ? "Arrows + Enter: select and edit  \u00b7  Shift+Enter: more  \u00b7  " + usual
        : hub.business.apart ? "Enter: show Business  \u00b7  Ctrl+D: put it back here  \u00b7  " + usual
        : "Left / Right: section  \u00b7  Down: into it, Esc: back  \u00b7  / : search  \u00b7  Ctrl+D: pop out  \u00b7  Ctrl+K: find anything  \u00b7  " + folds + "F1: help")

    width: 1400; height: 900
    minimumWidth: 900; minimumHeight: 600
    title: "FastRack"
    flags: Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
    color: Theme.bg
    onClosing: close => { if (hub.mayClose()) hub.closing(); else close.accepted = false }
    property bool shown: false
    onVisibleChanged: if (visible) shown = true
    // A Mac's green button goes from fullscreen to a normal window.
    onVisibilityChanged: if (root.visibility === Window.FullScreen || root.visibility === Window.Maximized || Theme.mac && root.visibility === Window.Windowed) hub.rememberFullscreen(root.visibility === Window.FullScreen)
    onActiveChanged: if (active && !hub.dialogs.current.kind) hub.activated()

    function home() { if (working && panel === "content" && toolPage.item) toolPage.item.start(); else keys.forceActiveFocus() }
    function enter(name) {
        if (lookSoon.running) look()                // where the keyboard is now, before it goes on
        if (name === "side" && (!side || !side.items().length)) return
        if (name === "side" && !sideOpen) hub.tracker.setSetting("details_collapsed", false)
        if (name === "tools" && !listed) return
        if (name !== "categories") hub.land()       // you go into it: until then you only pass it
        if (name === "tools" && hub.shownRow() >= 0) tool = hub.shownRow()
        panel = name
        if (name === "categories") { if (hub.frames.glanced) hub.frames.leave() } else if (name !== "tools") hub.frames.stay()
        if (name === "categories" || name === "tools") lastLeft = name
        if (name === "tools") hub.placeList.fold(false)
        if (name === "tools") look(); else glance = null
        home()
    }
    function leaveList() { lookSoon.stop(); hub.placeList.home(); enter("categories") }
    // What the keyboard is at in the list shows at once, as the places on the strip do. It only shows: Enter runs, opens or goes into it.
    function look() {
        lookSoon.stop()
        if (panel !== "tools" || creating) return
        const about = hub.look(tool)
        glance = about.name ? about : null
        Qt.callLater(home)
    }
    // Held down, the arrow passes what is on the way without opening each page.
    Timer { id: lookSoon; objectName: "lookSoon"; interval: 60; onTriggered: root.look() }
    function toRow(row) {
        row = Math.max(0, Math.min(listed - 1, row))
        if (row !== tool) { tool = row; lookSoon.restart() }
    }
    function useRow(shift) {                    // Enter in the list
        if (lookSoon.running) look()
        const row = hub.placeList.rows[tool], paged = !glance, runs = !shift && hub.tools.length && hub.tools[tool].direct
        if (row) hub.placeList.open(tool, shift); else hub.runTool(tool, shift)
        if (paged && !runs) enter("content"); else look()
    }
    function go(category) { enter("categories"); hub.select(category, false); hub.placeList.home() }
    function arrows(dx, dy, shift) {
        if (panel === "categories") { if (dy) hub.moveCategory(dy); else if (dx > 0) enter("tools") }
        else if (panel === "tools") { if (dx < 0) leaveList(); else toRow(tool + dy) }
        else if (panel === "side" && side) side.move(dx, dy)
        else if (page && !working) page.move(dx, dy, shift)
    }
    function activate(shift) {
        if (panel === "tools") useRow(shift)
        else if (panel === "side" && side) side.press(shift)
        else if (panel === "content" && shift && side) side.openMore(false)
        else if (panel === "content" && page && !working) page.activate()
    }
    function writeNote() {
        if (!side || !side.footHeight) return
        hub.land()
        if (!sideOpen) hub.tracker.setSetting("details_collapsed", false)
        side.writeNote()
    }
    function openDeck(pid) {
        const project = hub.tracker.deck(pid)
        if (!project.pid) return
        const deck = deckType.createObject(null, {hub: hub, project: project, x: root.x + root.width - 320, y: root.y + 120})
        decks.push(deck)
        deck.closing.connect(() => decks.splice(decks.indexOf(deck), 1))
    }
    function selectedAction(name) { if (hub.view === "overview" || hub.view === "projects") hub.tracker.do(name) }
    function back() { if (panel === "tools" && (working || glance)) leaveList(); else if (working) hub.frames.current.close(); else if (hub.backLabel) { hub.goBack(); enter("content") } }
    function find() {
        if (findBox.opened) { findBox.close(); return }
        if (!hub.toFront()) return
        jobPanel.close()
        findBox.open()
    }

    Binding { target: Theme; property: "light"; value: root.hub.light }
    Binding { target: Theme; property: "mac"; value: root.hub.mac }
    Binding { target: Theme; property: "compact"; value: root.width - bar.implicitWidth - (root.sideOpen ? 330 : 18) - Theme.gap - 40 < 900 }
    Component { id: deckType; Deck {} }
    DialogHost { dialogs: root.hub.dialogs; onAnswered: Qt.callLater(root.home) }
    // Made anew each time: Windows destroys it along with the window it was over.
    Loader { active: root.hub.dialogs.over !== null; sourceComponent: QuestionWindow { dialogs: root.hub.dialogs } }
    Loader { active: root.hub.business.apart; sourceComponent: BusinessWindow { hub: root.hub } }
    FormDialog { forms: root.hub.forms; onClosedAgain: Qt.callLater(root.home) }
    JobPanel { id: jobPanel; objectName: "jobPanel"; hub: root.hub; above: root.footer.height; onClosedAgain: Qt.callLater(root.home) }
    Connections { target: root.hub.jobs; function onShowAsked() { jobPanel.toggle() } }
    FindBox { id: findBox; hub: root.hub; onChosen: panel => { if (panel) root.enter(panel) } }
    Connections { target: root.hub.notes; function onAsked() { Qt.callLater(root.writeNote) } }
    Connections { target: root.hub.tracker; function onDeckRequested(pid) { root.openDeck(pid) } }
    Component { id: toolWindowType; ToolWindow {} }
    Connections {
        target: root.hub.frames
        function onPopAsked(frame) {
            const own = toolWindowType.createObject(null, {hub: root.hub, frame: frame, x: root.x + 80, y: root.y + 80})
            root.toolWindows.push(own)
            own.left.connect(() => root.toolWindows.splice(root.toolWindows.indexOf(own), 1))
        }
        function onChanged() {
            const frame = root.hub.frames.current, glanced = root.hub.frames.glanced, into = toolPage.glanced && !glanced
            toolPage.glanced = glanced
            if (frame === toolPage.shown) { if (frame && into && root.panel === "tools") { root.panel = "content"; Qt.callLater(root.home) } return }
            toolPage.shown = frame
            if (frame) { root.hub.land(); toolPage.setSource(frame.file, {hub: root.hub, frame: frame}); if (!glanced) root.panel = "content" } else toolPage.setSource("")
            Qt.callLater(root.home)
        }
    }
    Connections {
        target: root.hub
        function onSelectionChanged() { if (!root.working && root.panel === "side" && !root.side) root.panel = "content" }
        function onToolsChanged() { root.settle() }
        function onRefreshAsked(view) { if (root.page && root.page.refresh) root.page.refresh() }
    }

    Item {
        id: keys
        anchors.fill: parent
        focus: true
        Keys.onPressed: event => press(event)
        function press(event) {
            const hub = root.hub, shift = !!(event.modifiers & Qt.ShiftModifier)
            const jump = {[Qt.Key_V]: "VISUAL", [Qt.Key_R]: "REALTIME", [Qt.Key_A]: "AUDIO", [Qt.Key_P]: "PHYSICAL",
                          [Qt.Key_H]: "PHOTO", [Qt.Key_W]: "WEB", [Qt.Key_B]: "BUSINESS", [Qt.Key_D]: "DATA",
                          [Qt.Key_O]: "OVERVIEW", [Qt.Key_S]: "SANDBOX"}
            event.accepted = true
            if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier)) { event.accepted = false; return }
            if (root.creating) { event.accepted = false; return }
            if (shift && jump[event.key]) { root.go(jump[event.key]); return }
            if (shift && event.key === Qt.Key_C) { root.panel = "content"; hub.compose(); return }
            // A tool is in front of the page: what would change that unseen waits.
            if ((root.working || root.glancing) && ![Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter, Qt.Key_W, Qt.Key_A, Qt.Key_S, Qt.Key_D, Qt.Key_Q,
                                  Qt.Key_J, Qt.Key_R, Qt.Key_Escape, Qt.Key_Backspace].includes(event.key)) { event.accepted = false; return }
            const filter = {[Qt.Key_1]: () => hub.setScopes(["personal"]), [Qt.Key_2]: () => hub.setScopes(["client"]),
                            [Qt.Key_3]: () => hub.setScopes(["personal", "client"]), [Qt.Key_QuoteLeft]: () => hub.cycleScope(),
                            [Qt.Key_4]: () => hub.tracker.setStatus("active"), [Qt.Key_5]: () => hub.tracker.setStatus("sandbox"),
                            [Qt.Key_6]: () => hub.tracker.setStatus("archived"), [Qt.Key_7]: () => hub.tracker.setStatus("all")}[event.key]
            if (filter) {           // only where the filters show: elsewhere they would change unseen
                if (hub.view === "projects") filter(); else event.accepted = false
                return
            }
            switch (event.key) {
                case Qt.Key_Up: root.arrows(0, -1, shift); break
                case Qt.Key_Down: root.arrows(0, 1, shift); break
                case Qt.Key_Left: root.arrows(-1, 0, shift); break
                case Qt.Key_Right: root.arrows(1, 0, shift); break
                case Qt.Key_Home: if (root.panel === "content" && root.page.edge) root.page.edge(false); break
                case Qt.Key_End: if (root.panel === "content" && root.page.edge) root.page.edge(true); break
                case Qt.Key_Return: case Qt.Key_Enter: root.activate(shift); break
                case Qt.Key_W: root.panel === "side" ? root.side.move(0, -1) : root.panel === "tools" ? root.leaveList() : root.enter("categories"); break
                case Qt.Key_S: root.panel === "side" ? root.side.move(0, 1) : root.enter("tools"); break
                case Qt.Key_A: root.enter(root.panel === "side" ? "content" : root.panel === "content" ? root.listOpen ? root.lastLeft : "categories" : root.panel); break
                case Qt.Key_D: root.enter(root.working ? "content" : root.panel === "content" ? "side" : root.panel === "side" ? "side" : "content"); break
                case Qt.Key_Escape: if (root.panel === "tools") root.leaveList(); else if (root.working) hub.frames.current.close(); else if (root.panel === "side") root.enter("content"); else event.accepted = false; break
                case Qt.Key_Q: hub.placeList.fold(root.listOpen); if (!root.listOpen && root.panel === "tools") root.enter("content"); break
                case Qt.Key_E: hub.tracker.setSetting("details_collapsed", root.sideOpen); break
                case Qt.Key_T: if (hub.view === "projects") hub.tracker.setSetting("view_mode", hub.tracker.gridView ? "list" : "grid"); else if (root.page && root.page.toggleView) root.page.toggleView(); break
                case Qt.Key_F: if (hub.view === "projects" || hub.view === "overview") hub.tracker.star(); break
                case Qt.Key_R: if (lookSoon.running) root.look(); if (root.glancing) { if (!event.isAutoRepeat) root.useRow(false) } else if (root.working) { if (!event.isAutoRepeat) hub.frames.current.go() } else if (root.side && root.side.source && !event.isAutoRepeat) root.side.source.do("green"); break
                case Qt.Key_Menu: if (root.side && root.side.openMore) root.side.openMore(false); break
                case Qt.Key_G: case Qt.Key_0: hub.view === "overview" ? hub.tracker.do("open") : hub.openCategoryFolder(); break
                case Qt.Key_N: if (root.side && root.side.chosen && root.side.footHeight) root.writeNote(); else hub.openNotes(); break
                case Qt.Key_Period: hub.openNotes(); break
                case Qt.Key_J: if (hub.jobs.count) jobPanel.open(); break
                case Qt.Key_Backspace: root.back(); break
                case Qt.Key_Slash: if (root.page && root.page.search) root.page.search(); break
                default: event.accepted = false
            }
        }
    }
    component Hot: Shortcut { enabled: !root.hub.dialogs.current.kind && !root.hub.forms.spec.title && !findBox.opened }
    // Also from the windows beside the hub: Business, a project's pop-out, Settings.
    Shortcut { sequence: "Ctrl+K"; context: Qt.ApplicationShortcut; enabled: !root.hub.dialogs.current.kind && !root.hub.forms.spec.title && !root.creating; onActivated: root.find() }
    Hot { sequence: "F1"; onActivated: root.hub.openHelp() }
    Hot { sequences: Theme.mac ? ["F5", "Ctrl+R"] : ["F5"]; onActivated: root.hub.refresh() }
    Hot { sequence: Theme.mac ? "Meta+Ctrl+F" : "F11"; onActivated: if (root.hub.f11Pressed()) root.visibility = root.visibility === Window.FullScreen ? Window.Maximized : Window.FullScreen }
    Hot { sequence: "Ctrl+N"; onActivated: root.hub.newProject() }
    Hot { sequence: "Ctrl+,"; onActivated: root.hub.openSettings("") }
    Hot { sequence: "Ctrl+L"; onActivated: root.hub.openLogs() }
    Hot { sequence: "Ctrl+F"; onActivated: { const at = root.working ? toolPage.item : root.page; if (at && at.search) at.search() } }
    Hot { sequence: "Ctrl+D"; onActivated: root.working ? root.hub.frames.current.popOut() : root.hub.view === "business" ? root.hub.business.popOut() : root.selectedAction("deck") }
    Hot { sequence: "Ctrl+I"; onActivated: root.selectedAction("record") }

    header: Rectangle {
        height: 48
        color: Theme.raised
        RowLayout {
            anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
            spacing: 10
            Image { source: "image://logo/" + Theme.strong.toString().slice(-6); sourceSize.height: 60; Layout.preferredHeight: 28; Layout.preferredWidth: 42; fillMode: Image.PreserveAspectFit; mipmap: true }
            Text { text: "FASTRACK"; color: Theme.fg; font { pixelSize: 20; bold: true } }
            Text { text: root.hub.version; color: Theme.muted; font.pixelSize: 13 }
            Item { Layout.fillWidth: true }
            Rectangle {
                id: findButton
                objectName: "findButton"
                Layout.preferredWidth: 340; Layout.minimumWidth: 110; Layout.fillWidth: true; Layout.maximumWidth: 340
                implicitHeight: 30; radius: 5
                opacity: root.creating ? 0.45 : 1
                color: findArea.containsMouse ? Theme.hover : Theme.field
                border.color: Theme.line
                Text { anchors { left: parent.left; leftMargin: 12; right: findKeys.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                       elide: Text.ElideRight; text: "Find or start anything"; color: Theme.dim; font.pixelSize: 13 }
                Text { id: findKeys; anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                       text: Theme.keys("Ctrl+K"); color: Theme.dim; font.pixelSize: 12 }
                MouseArea { id: findArea; anchors.fill: parent; enabled: !root.creating; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onEntered: root.hub.set_hint("Projects, tools, folders and settings, the last jobs first"); onExited: root.hub.set_hint(""); onClicked: root.find() }
            }
            Item { Layout.fillWidth: true }
            FlatButton { text: "Refresh"; hint: "Refresh what's on screen (F5)"; onHinted: t => root.hub.set_hint(t); onClicked: root.hub.refresh() }
            FlatButton { text: "Settings"; hint: "Settings (Ctrl+,)"; onHinted: t => root.hub.set_hint(t); onClicked: root.hub.openSettings("") }
            FlatButton { text: "Help"; hint: "Keyboard shortcuts (F1)"; onHinted: t => root.hub.set_hint(t); onClicked: root.hub.openHelp() }
            FlatButton { objectName: "exit"; visible: root.visibility === Window.FullScreen; text: "Exit"; base: Theme.close; onClicked: root.close() }
        }
    }

    footer: Rectangle {
        height: root.hub.logOpen ? 196 : 36
        color: Theme.raised
        Rectangle { width: parent.width; height: 1; color: Theme.line }
        Text {
            id: logToggle
            x: 20; height: 36; verticalAlignment: Text.AlignVCenter
            text: (root.hub.logOpen ? "\u25bc" : "\u25b6") + "  Status Log"; color: Theme.fg; font.pixelSize: 13
            MouseArea { anchors { fill: parent; margins: -4 } cursorShape: Qt.PointingHandCursor; onClicked: root.hub.setLogOpen(!root.hub.logOpen) }
        }
        Text {
            id: logs
            objectName: "logs"
            anchors { left: logToggle.right; leftMargin: 24 }
            height: 36; verticalAlignment: Text.AlignVCenter
            text: "Logs folder"; color: logsArea.containsMouse ? Theme.fg : Theme.muted; font.pixelSize: 13
            MouseArea { id: logsArea; anchors { fill: parent; margins: -4 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: root.hub.set_hint("Open the logs folder (Ctrl+L)"); onExited: root.hub.set_hint(""); onClicked: root.hub.openLogs() }
        }
        Text {
            id: jobsText
            objectName: "jobs"
            visible: root.hub.jobs.count > 0
            anchors { left: logs.right; leftMargin: 24 }
            height: 36; verticalAlignment: Text.AlignVCenter
            text: "Jobs"; color: jobsArea.containsMouse ? Theme.fg : Theme.muted; font.pixelSize: 13
            MouseArea { id: jobsArea; anchors { fill: parent; margins: -4 } hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onEntered: root.hub.set_hint("What ran, and what it said (J)"); onExited: root.hub.set_hint(""); onClicked: jobPanel.toggle() }
        }
        JobBar { id: jobBar; hub: root.hub; y: 5; anchors { left: jobsText.right; leftMargin: 14 } room: (root.width - x) * 0.7 }
        Text {
            objectName: "keysHere"
            anchors { left: jobsText.visible ? jobBar.right : logs.right; leftMargin: 26; right: parent.right; rightMargin: 20 }
            height: 36; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignRight
            elide: Text.ElideRight; textFormat: Text.PlainText
            text: Theme.keys(root.hub.hint || says && root.hub.lastLine || root.keysHere)
            color: says && !root.hub.hint ? ({error: Theme.error, warning: Theme.warning})[root.hub.lastKind] || Theme.muted : Theme.muted; font.pixelSize: 12
            // A new line of the log shows for a while, then the keys again.
            property bool says: false
            readonly property int lines: root.hub.log.count
            onLinesChanged: { says = !root.hub.logOpen; lineTime.interval = root.hub.lastKind === "error" ? 60000 : 10000; lineTime.restart() }
            Timer { id: lineTime; objectName: "lineTime"; onTriggered: parent.says = false }
        }
        Rectangle { anchors { fill: logView; leftMargin: -10; topMargin: -8; bottomMargin: -8 } color: Theme.bg; visible: logView.visible }
        LogView {
            id: logView
            anchors { fill: parent; topMargin: 44; leftMargin: 30; rightMargin: 20; bottomMargin: 18 }
            visible: root.hub.logOpen
            model: visible ? root.hub.log : null
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // Over the page, which has its new width at once while the island beside it still shrinks.
        Sidebar { id: bar; z: 1; Layout.fillHeight: true; hub: root.hub; panel: root.panel; tool: root.tool; onEntered: name => root.enter(name); onToolPicked: i => { root.tool = i; if (root.panel === "tools") lookSoon.restart() }
                  busy: root.working || root.glancing || root.creating; narrow: root.width < 1000 }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Rectangle { z: 3; x: Theme.gap; y: Theme.gap; width: 3; height: parent.height - 2 * y; radius: 1.5; color: Theme.accent; visible: root.panel === "content" && !root.creating }
            Rectangle { z: 2; anchors.fill: parent; color: Theme.bg; visible: root.working; MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onWheel: event => event.accepted = true } }
            OverviewPage { id: overview; anchors { fill: parent; margins: 20 } visible: root.hub.view === "overview"; hub: root.hub; onTouched: root.enter("content"); onMoreAsked: at => { details.pointer = at; details.openMore(true) } }
            ProjectsPage { id: projects; anchors { fill: parent; margins: 20 } visible: root.hub.view === "projects" && !root.creating; hub: root.hub; onTouched: root.enter("content"); onBack: root.back(); onMoreAsked: at => { details.pointer = at; details.openMore(true) } }
            Loader {
                id: extra
                anchors.fill: parent
                readonly property string file: ({business: "BusinessPage.qml", sandbox: "SandboxPage.qml", data: ({hardware: "HardwarePage.qml", setup: "DataSetup.qml", home: "DataGlance.qml"})[root.hub.placeList.dataPage] || "DataPage.qml"})[root.hub.view] || ""
                active: file !== "" && root.shown       // not while this loads: Business is drawn by tkqt.py, which gets the window after that
                onFileChanged: if (file) setSource(file, {hub: root.hub})
                Component.onCompleted: if (file) setSource(file, {hub: root.hub})
                Connections { target: extra.item; ignoreUnknownSignals: true; function onLeaving() { root.home() }
                    function onBack() { root.back() }
                    // In Business this can be a click in a field, which keeps the keys.
                    function onTouched() { if (root.hub.view === "business") root.panel = "content"; else root.enter("content") } }
                onLoaded: if (item.fallback !== undefined) item.fallback = keys
            }
            Loader {
                anchors.fill: parent
                active: root.creating
                sourceComponent: NewProject { hub: root.hub; onClosed: root.home(); Component.onCompleted: begin() }
                onActiveChanged: if (!active) root.home()
            }
            GlancePage { z: 2; objectName: "glancePage"; anchors.fill: parent; visible: root.glancing; about: root.glance || ({}); onPressed: root.useRow(false) }
            Loader {
                id: toolPage
                property var shown: null
                property bool glanced: false
                z: 2
                anchors.fill: parent
                focus: true
                // A click in a field or list of a tool that only shows goes into it.
                onActiveFocusChanged: if (activeFocus && root.panel === "tools") { root.hub.frames.stay(); root.panel = "content" }
                Connections { target: toolPage.item; ignoreUnknownSignals: true; function onPassed(event) { keys.press(event) } }
            }
        }

        DetailsPanel { id: details; Layout.fillHeight: true; hub: root.hub; visible: !root.working && !root.glancing && (root.hub.view === "overview" || root.hub.view === "projects" && !root.creating); open: root.sideOpen; active: visible && root.panel === "side"; onKeysFree: root.home() }
    }
}
