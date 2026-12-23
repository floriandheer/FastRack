import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    required property var hub

    property string panel: "categories"         // categories, tools, content or side: what the arrow keys move in
    property string lastLeft: "categories"
    property int tool: 0
    property bool sidebarOpen: true
    readonly property bool sideOpen: !hub.tracker.detailsCollapsed
    readonly property bool creating: hub.creation.active
    readonly property Item page: hub.view === "projects" ? projects : hub.view === "overview" ? overview : extra.item
    readonly property Item side: hub.view === "projects" ? details : hub.view === "overview" ? boardPanel
                                 : extra.item && extra.item.side ? extra.item.side : null

    width: 1400; height: 900
    minimumWidth: 900; minimumHeight: 600
    title: "FastRack"
    flags: Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
    color: Theme.bg
    font.family: "Segoe UI"
    onClosing: hub.closing()
    onVisibilityChanged: if (root.visibility === Window.FullScreen || root.visibility === Window.Maximized) hub.rememberFullscreen(root.visibility === Window.FullScreen)
    onActiveChanged: if (active && !hub.dialogs.current.kind) hub.activated()

    function home() { keys.forceActiveFocus() }
    function enter(name) {
        if (name === "side" && (!side || !side.items().length)) return
        if (name === "side" && !sideOpen) hub.tracker.setSetting("details_collapsed", false)
        if (name === "tools" && !hub.tools.length) return
        panel = name
        if (name === "categories" || name === "tools") { lastLeft = name; sidebarOpen = true }
        home()
    }
    function go(category) { enter("categories"); hub.select(category, false) }
    function arrows(dx, dy, shift) {
        if (panel === "categories") hub.moveCategory(dx, dy)
        else if (panel === "tools") tool = Math.max(0, Math.min(hub.tools.length - 1, tool + dy))
        else if (panel === "side" && side) side.move(dx, dy)
        else if (page) page.move(dx, dy, shift)
    }
    function activate(shift) {
        if (panel === "tools") hub.runTool(tool, shift)
        else if (panel === "side" && side) side.press(shift)
        else if (panel === "content" && page) page.activate()
    }
    function openDeck(pid) {
        const project = hub.tracker.deck(pid)
        if (project.pid) deckType.createObject(null, {hub: hub, project: project, x: root.x + root.width - 320, y: root.y + 120})
    }
    function selectedAction(name) { hub.view === "overview" ? hub.overview.do(name) : hub.view === "projects" ? hub.tracker.do(name) : 0 }

    Component { id: deckType; Deck {} }
    DialogHost { dialogs: root.hub.dialogs; onAnswered: Qt.callLater(root.home) }
    // Made anew each time: Windows destroys it along with the window it was over.
    Loader { active: root.hub.dialogs.over !== null; sourceComponent: QuestionWindow { dialogs: root.hub.dialogs } }
    FormDialog { forms: root.hub.forms; onClosedAgain: Qt.callLater(root.home) }
    Connections { target: root.hub.tracker; function onDeckRequested(pid) { root.openDeck(pid) } }
    Connections {
        target: root.hub
        function onSelectionChanged() { if (root.panel === "side" && !root.side) root.panel = "content" }
        function onToolsChanged() { root.tool = Math.max(0, Math.min(root.tool, root.hub.tools.length - 1)) }
        function onRefreshAsked(view) { if (root.page && root.page.refresh) root.page.refresh() }
    }

    Item {
        id: keys
        anchors.fill: parent
        focus: true
        Keys.onPressed: event => {
            const hub = root.hub, shift = !!(event.modifiers & Qt.ShiftModifier)
            const jump = {[Qt.Key_V]: "VISUAL", [Qt.Key_R]: "REALTIME", [Qt.Key_A]: "AUDIO", [Qt.Key_P]: "PHYSICAL",
                          [Qt.Key_H]: "PHOTO", [Qt.Key_W]: "WEB", [Qt.Key_B]: "BUSINESS", [Qt.Key_D]: "DATA",
                          [Qt.Key_O]: "OVERVIEW"}
            event.accepted = true
            if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier)) { event.accepted = false; return }
            if (root.creating) { event.accepted = false; return }
            if (shift && jump[event.key]) { root.go(jump[event.key]); return }
            switch (event.key) {
                case Qt.Key_Up: root.arrows(0, -1, shift); break
                case Qt.Key_Down: root.arrows(0, 1, shift); break
                case Qt.Key_Left: root.arrows(-1, 0, shift); break
                case Qt.Key_Right: root.arrows(1, 0, shift); break
                case Qt.Key_Home: if (root.panel === "content" && root.page.edge) root.page.edge(false); break
                case Qt.Key_End: if (root.panel === "content" && root.page.edge) root.page.edge(true); break
                case Qt.Key_Return: case Qt.Key_Enter: root.activate(shift); break
                case Qt.Key_W: root.panel === "side" ? root.side.move(0, -1) : root.enter("categories"); break
                case Qt.Key_S: root.panel === "side" ? root.side.move(0, 1) : root.enter("tools"); break
                case Qt.Key_A: root.enter(root.panel === "side" ? "content" : root.panel === "content" ? root.lastLeft : root.panel); break
                case Qt.Key_D: root.enter(root.panel === "content" ? "side" : root.panel === "side" ? "side" : "content"); break
                case Qt.Key_Escape: if (root.panel === "side") root.enter("content"); else event.accepted = false; break
                case Qt.Key_Q: root.sidebarOpen = !root.sidebarOpen; break
                case Qt.Key_E: hub.tracker.setSetting("details_collapsed", root.sideOpen); if (!root.sideOpen && root.panel === "side") root.enter("content"); break
                case Qt.Key_T: if (hub.view === "projects") hub.tracker.setSetting("view_mode", hub.tracker.gridView ? "list" : "grid"); else if (root.page && root.page.toggleView) root.page.toggleView(); break
                case Qt.Key_F: if (hub.view === "projects") hub.tracker.star(); else if (hub.view === "overview") hub.overview.do("star"); break
                case Qt.Key_G: case Qt.Key_0: hub.view === "overview" && root.panel !== "categories" ? hub.overview.do("open") : hub.openCategoryFolder(); break
                case Qt.Key_N: case Qt.Key_Period: hub.openNotes(); break
                case Qt.Key_Slash: if (root.page && root.page.search) root.page.search(); break
                case Qt.Key_1: hub.setScopes(["personal"]); break
                case Qt.Key_2: hub.setScopes(["client"]); break
                case Qt.Key_3: hub.setScopes(["personal", "client"]); break
                case Qt.Key_QuoteLeft: hub.cycleScope(); break
                case Qt.Key_4: hub.tracker.toggleStatus("active"); break
                case Qt.Key_5: hub.tracker.toggleStatus("sandbox"); break
                case Qt.Key_6: hub.tracker.toggleStatus("archived"); break
                default: event.accepted = false
            }
        }
    }
    component Hot: Shortcut { enabled: !root.hub.dialogs.current.kind && !root.hub.forms.spec.title }
    Hot { sequence: "F1"; onActivated: root.hub.openHelp() }
    Hot { sequence: "F5"; onActivated: root.hub.refresh() }
    Hot { sequence: "F11"; onActivated: if (root.hub.f11Pressed()) root.visibility = root.visibility === Window.FullScreen ? Window.Maximized : Window.FullScreen }
    Hot { sequence: "Ctrl+N"; onActivated: root.hub.newProject() }
    Hot { sequence: "Ctrl+,"; onActivated: root.hub.openSettings("") }
    Hot { sequence: "Ctrl+L"; onActivated: root.hub.openLogs() }
    Hot { sequence: "Ctrl+F"; onActivated: if (root.page && root.page.search) root.page.search() }
    Hot { sequence: "Ctrl+D"; onActivated: root.selectedAction("deck") }
    Hot { sequence: "Ctrl+I"; onActivated: root.selectedAction("record") }

    header: Rectangle {
        height: 72
        color: Theme.raised
        RowLayout {
            anchors { fill: parent; leftMargin: 20; rightMargin: 20 }
            spacing: 10
            Image { source: root.hub.logo; sourceSize.height: 80; Layout.preferredHeight: 40; Layout.preferredWidth: 60; fillMode: Image.PreserveAspectFit; mipmap: true }
            Text { text: "FASTRACK"; color: Theme.fg; font { pixelSize: 30; bold: true } }
            Text { text: root.hub.version; color: Theme.muted; font.pixelSize: 13 }
            Item { Layout.fillWidth: true }
            FlatButton { text: "Refresh"; hint: "Refresh what's on screen (F5)"; onHinted: t => root.hub.set_hint(t); onClicked: root.hub.refresh() }
            FlatButton { text: "Logs"; hint: "Open the logs folder (Ctrl+L)"; onHinted: t => root.hub.set_hint(t); onClicked: root.hub.openLogs() }
            FlatButton { text: "Settings"; hint: "Settings (Ctrl+,)"; onHinted: t => root.hub.set_hint(t); onClicked: root.hub.openSettings("") }
            FlatButton { text: "Help"; hint: "Keyboard shortcuts (F1)"; onHinted: t => root.hub.set_hint(t); onClicked: root.hub.openHelp() }
            FlatButton { text: "Exit"; base: "#8e2a2a"; onClicked: root.close() }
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
            anchors { left: logToggle.right; leftMargin: 40; right: parent.right; rightMargin: 20 }
            height: 36; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignRight
            elide: Text.ElideRight; textFormat: Text.PlainText
            text: root.hub.hint || !root.hub.logOpen && root.hub.lastLine || "WASD: panels  \u00b7  Arrows + Enter: move and open  \u00b7  F: star  \u00b7  T: list or grid  \u00b7  Q / E: fold panels  \u00b7  F1: help"
            color: Theme.muted; font.pixelSize: 12
        }
        Rectangle { anchors { fill: logView; leftMargin: -10; topMargin: -8; bottomMargin: -8 } color: Theme.bg; visible: logView.visible }
        ListView {
            id: logView
            anchors { fill: parent; topMargin: 44; leftMargin: 30; rightMargin: 20; bottomMargin: 18 }
            visible: root.hub.logOpen
            model: visible ? root.hub.log : null
            clip: true
            ScrollBar.vertical: ScrollBar {}
            onCountChanged: Qt.callLater(positionViewAtEnd)
            delegate: Item {
                id: entry
                required property string time
                required property string line
                required property string kind
                width: ListView.view.width - 20; height: message.height
                Text { text: "[" + entry.time + "]"; color: Theme.muted; font: message.font }
                Text {
                    id: message
                    x: 78; width: parent.width - 78; wrapMode: Text.Wrap; textFormat: Text.PlainText
                    text: entry.line
                    color: ({success: "#3fb950", warning: Theme.warning, error: Theme.error})[entry.kind] || Theme.fg
                    font { family: "Consolas"; pixelSize: 12 }
                }
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: root.sidebarOpen ? 300 : 0
            Behavior on Layout.preferredWidth { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            clip: true
            color: Theme.bg
            Sidebar { width: 300; height: parent.height; hub: root.hub; panel: root.panel; tool: root.tool; onEntered: name => root.enter(name); onToolPicked: i => root.tool = i }
        }
        Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.line }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Rectangle { z: 3; width: 3; height: parent.height; color: Theme.accent; visible: root.panel === "content" && !root.creating }
            OverviewPage { id: overview; anchors { fill: parent; margins: 20 } visible: root.hub.view === "overview"; hub: root.hub; onTouched: root.enter("content") }
            ProjectsPage { id: projects; anchors { fill: parent; margins: 20 } visible: root.hub.view === "projects" && !root.creating; hub: root.hub; onTouched: root.enter("content") }
            Loader {
                id: extra
                anchors.fill: parent
                readonly property string file: ({business: "BusinessPage.qml", sandbox: "SandboxPage.qml", data: "DataPage.qml"})[root.hub.view] || ""
                active: file !== ""
                onFileChanged: if (file) setSource(file, {hub: root.hub})
                Component.onCompleted: if (file) setSource(file, {hub: root.hub})
                Connections { target: extra.item; ignoreUnknownSignals: true; function onTouched() { root.panel = "content" } function onLeaving() { root.home() } }
                onLoaded: if (item.fallback !== undefined) item.fallback = keys
            }
            Loader {
                anchors.fill: parent
                active: root.creating
                sourceComponent: NewProject { hub: root.hub; onClosed: root.home(); Component.onCompleted: begin() }
                onActiveChanged: if (!active) root.home()
            }
        }

        DetailsPanel { id: details; Layout.fillHeight: true; hub: root.hub; visible: root.hub.view === "projects" && !root.creating; open: root.sideOpen; active: visible && root.panel === "side" }
        BoardPanel { id: boardPanel; Layout.fillHeight: true; hub: root.hub; visible: root.hub.view === "overview"; open: root.sideOpen; active: visible && root.panel === "side" }
    }
}
