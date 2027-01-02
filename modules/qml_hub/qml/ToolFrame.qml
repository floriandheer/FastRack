import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The page every tool has (frames.py): its name, its settings in one line, what to choose from, and its button at the bottom right.
FocusScope {
    id: page
    required property var hub
    required property var frame
    property bool unfolded: frame.opensUnfolded           // the settings
    signal passed(var event)                // a key that isn't for a tool

    // What the bar at the bottom of the hub says, and the line beside the button in a window of its own.
    readonly property string keysHere: (frame.rows.count ? (frame.chooses ? "Space: choose  \u00b7  " + (frame.one ? "" : "Ctrl+A: all or none  \u00b7  ") : "") + "Enter: open  \u00b7  " : "") + (frame.finds ? "/: search  \u00b7  " : "")
        + (frame.tiles.length > 1 ? "Left/Right: " + frame.tiles.map(t => t.name).join(", ") + "  \u00b7  " : "") + (frame.menu.length ? "Shift+Enter: more  \u00b7  " : "")
        + (frame.sides.length ? "Left/Right: " + frame.sides.map(s => s[1]).join(" or ") + "  \u00b7  " : "")
        + (frame.can ? "R: " + frame.green + "  \u00b7  " : "") + "Ctrl+D: " + (frame.popped ? "put it back" : "pop out") + "  \u00b7  Esc: " + (frame.popped ? "close" : "back")
    function start() { list.forceActiveFocus() }
    function openMenu() { menu.fill(frame.menu); const at = more.mapToItem(null, 0, more.height + 4); menu.openAt(at.x, at.y) }
    function unfold(on) { unfolded = on; if (!on) start() }

    Keys.onPressed: event => {
        const control = !!(event.modifiers & Qt.ControlModifier)
        event.accepted = true
        if (event.key === Qt.Key_Escape) { if (list.activeFocus) frame.close(); else start() }
        else if (control && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) { if (!event.isAutoRepeat) frame.go() }
        else if ((event.modifiers & Qt.ShiftModifier) && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && frame.menu.length) openMenu()
        else if (control && event.key === Qt.Key_A) frame.tickAll()
        else if (control || event.modifiers & Qt.AltModifier) event.accepted = false
        else if (event.key === Qt.Key_R && !(event.modifiers & Qt.ShiftModifier)) { if (!event.isAutoRepeat) frame.go() }
        else if (find.visible && event.text === "/") { find.forceActiveFocus(); find.selectAll() }
        else page.passed(event)
    }

    MoreMenu {
        id: menu
        parent: Overlay.overlay
        onHinted: t => page.hub.set_hint(t)
        onChosen: command => page.frame.pressAlso(command)
        onClosedAgain: page.start()
    }
    Instantiator {
        model: page.frame.signs
        delegate: MonitorSign { onClosedAgain: page.frame.unsign() }
    }

    ColumnLayout {
        anchors { fill: parent; margins: 20 }
        spacing: 14
        RowLayout {
            spacing: 10
            FlatButton { objectName: "toolBack"; visible: !page.frame.popped; text: "\u2039 Back"; hint: "Back to the page it was opened from (Esc)"; onHinted: t => page.hub.set_hint(t); onClicked: page.frame.close() }
            Glyph { text: page.frame.icon; color: Theme.tint(page.frame.color); size: 22 }
            Text { objectName: "toolTitle"; text: page.frame.title; color: Theme.fg; font { pixelSize: 22; bold: true } }
            Text { Layout.fillWidth: true; topPadding: 6; elide: Text.ElideRight; textFormat: Text.PlainText; text: page.frame.about; color: Theme.muted; font.pixelSize: 13 }
            FlatButton { id: more; objectName: "toolMore"; visible: page.frame.moreHint !== "" || page.frame.menu.length > 0; text: page.frame.menu.length ? "More  \u25be" : "More\u2026"
                         hint: page.frame.menu.length ? "What is rarely needed (Shift+Enter)" : page.frame.moreHint; onHinted: t => page.hub.set_hint(t); onClicked: page.frame.menu.length ? page.openMenu() : page.frame.more() }
            FlatButton { objectName: "toolPop"; text: page.frame.popped ? "Put it back" : "Pop out"; hint: "In a window of its own, for another screen (Ctrl+D)"; onHinted: t => page.hub.set_hint(t); onClicked: page.frame.popOut() }
        }
        RowLayout {
            visible: page.frame.tiles.length > 0
            spacing: 10
            Repeater {
                model: page.frame.tiles
                MonitorTile { required property var modelData; tile_: modelData; Layout.fillWidth: true; Layout.preferredWidth: 200; enabledLook: !page.frame.running
                              onClicked: { page.frame.put("display", modelData.key); page.start() } }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            visible: page.frame.options.length > 0 || page.frame.sides.length > 0 || page.frame.summary !== ""
            implicitHeight: settings.height + 16
            radius: 8; color: Theme.card
            border.color: Theme.line
            Column {
                id: settings
                readonly property int labels: page.frame.options.some(o => o.kind !== "check" && o.label.length > 7) ? 110 : 60
                x: 14; y: 8; width: parent.width - 22
                spacing: 8
                Item {
                    width: parent.width; height: 30
                    Text { objectName: "toolSettled"; anchors { left: sides.visible ? sides.right : parent.left; leftMargin: sides.visible ? 12 : 0; right: fold.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                           elide: Text.ElideMiddle; textFormat: Text.PlainText; text: page.frame.summary; color: Theme.fg; font.pixelSize: 13 }
                    MouseArea { enabled: fold.visible; anchors { fill: parent; rightMargin: fold.width } cursorShape: Qt.PointingHandCursor; onClicked: page.unfold(!page.unfolded) }
                    Segments { id: sides; objectName: "toolSides"; visible: page.frame.sides.length > 0; enabled: !page.frame.running; opacity: enabled ? 1 : 0.5
                               options: page.frame.sides; value: page.frame.now.side || ""; onPicked: key => { page.frame.put("side", key); page.start() } onHinted: t => page.hub.set_hint(t) }
                    FlatButton { id: fold; objectName: "toolSettings"; visible: page.frame.folds && page.frame.options.length > 0; activeFocusOnTab: visible; focused: activeFocus; anchors.right: parent.right; text: "Settings  " + (page.unfolded ? "\u25b2" : "\u25bc")
                                 Keys.onSpacePressed: page.unfold(!page.unfolded); Keys.onReturnPressed: page.unfold(!page.unfolded); onClicked: page.unfold(!page.unfolded) }
                }
                Flickable {
                    // At most three lines of them: more scroll.
                    visible: page.frame.labels.length > 0
                    width: parent.width; height: Math.min(held.height, 102); contentHeight: held.height
                    clip: true; boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    Flow {
                        id: held
                        width: parent.width - 12; spacing: 6
                        Repeater {
                            model: page.frame.labels
                            Rectangle {
                                id: label
                                required property var modelData
                                objectName: "toolLabel"
                                width: Math.min(300, labelled.implicitWidth + 46); height: 30; radius: 8
                                color: Theme.button; border.color: Theme.line
                                HoverHandler { onHoveredChanged: page.hub.set_hint(hovered ? label.modelData[2] : "") }
                                Text { id: labelled; objectName: "toolLabelName"; anchors { left: parent.left; leftMargin: 14; right: cross.left; verticalCenter: parent.verticalCenter }
                                       elide: Text.ElideMiddle; textFormat: Text.PlainText; text: label.modelData[1]; color: Theme.on(Theme.button); font { pixelSize: 13; bold: true } }
                                FlatButton { id: cross; objectName: "toolLabelOff"; anchors { right: parent.right; rightMargin: 2; verticalCenter: parent.verticalCenter } width: 26; height: 26; text: "\u00d7"; enabledLook: !page.frame.running
                                             onClicked: { page.frame.pressLabel(label.modelData[0]); page.start() } }
                            }
                        }
                    }
                }
                Repeater {
                    model: page.unfolded ? page.frame.options : []
                    Row {
                        id: setting
                        required property var modelData
                        readonly property var value: page.frame.now[modelData.name]
                        readonly property string kind: modelData.kind
                        readonly property bool where: kind === "folder" || kind === "file" || kind === "save"
                        enabled: !page.frame.running
                        opacity: enabled ? 1 : 0.5
                        spacing: 8
                        Text { visible: setting.kind !== "check"; width: settings.labels; height: 30; verticalAlignment: Text.AlignVCenter; text: setting.modelData.label; color: Theme.muted; font.pixelSize: 13 }
                        Field { objectName: "tool-" + setting.modelData.name; visible: setting.where || setting.kind === "text"; width: Math.min(setting.where ? 520 : 240, settings.width - 110 - settings.labels); text: visible ? setting.value || "" : ""; placeholderText: setting.where ? setting.modelData.hint : ""
                                onEditingFinished: page.frame.put(setting.modelData.name, text) }
                        FlatButton { visible: setting.where; text: "Browse\u2026"; onClicked: page.frame.browse(setting.modelData.name) }
                        Segments { objectName: "tool-" + setting.modelData.name; visible: setting.kind === "choice"; options: visible ? setting.modelData.choices : []; value: visible ? setting.value || "" : ""
                                   onPicked: key => page.frame.put(setting.modelData.name, key); onHinted: t => page.hub.set_hint(t) }
                        Pick { objectName: "tool-" + setting.modelData.name; visible: setting.kind === "pick"; width: 240; model: visible ? setting.modelData.choices : []; value: visible ? setting.value || "" : ""
                               onPicked: text => page.frame.put(setting.modelData.name, text) }
                        Check { objectName: "tool-" + setting.modelData.name; visible: setting.kind === "check"; text: setting.modelData.label; on: setting.value === true; onToggled: on => page.frame.put(setting.modelData.name, on) }
                        Text { visible: !setting.where; height: 30; verticalAlignment: Text.AlignVCenter; text: setting.modelData.hint; color: Theme.dim; font.pixelSize: 11 }
                    }
                }
            }
        }
        Text {
            objectName: "toolResult"
            Layout.fillWidth: true
            visible: text !== ""
            wrapMode: Text.Wrap; textFormat: Text.PlainText
            text: page.frame.result && ({good: "\u2713  ", error: "!  ", warning: "!  "})[page.frame.tone] + page.frame.result
            color: ({good: Theme.good, error: Theme.error, warning: Theme.warning})[page.frame.tone] || Theme.muted; font.pixelSize: 13
        }
        RowLayout {
          spacing: 14
          Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true
            radius: 8; color: Theme.card
            border.color: list.activeFocus ? Theme.accent : Theme.line
            Text {
                objectName: "toolEmpty"
                visible: list.count === 0
                anchors.centerIn: parent; width: Math.min(560, parent.width - 40)
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; textFormat: Text.PlainText
                text: page.frame.finding && !page.frame.reading ? "Nothing has these words." : page.frame.empty; color: page.frame.warns ? Theme.warning : Theme.muted; font.pixelSize: 13
            }
            RowLayout {
                id: head
                visible: list.count > 0 || page.frame.finding !== ""
                x: 14; y: 6; width: parent.width - 28; height: 32
                spacing: 12
                Check { objectName: "toolAll"; visible: page.frame.chooses; activeFocusOnTab: false; locked: page.frame.running || page.frame.one; text: page.frame.finding ? page.frame.picked + " chosen" : page.frame.picked === list.count ? "All" : page.frame.picked + " of " + list.count; on: list.count > 0 && page.frame.picked === list.count
                        onToggled: { page.frame.tickAll(); page.start() } }
                Field { id: find; objectName: "toolFind"; visible: page.frame.finds; Layout.preferredWidth: 220; Layout.preferredHeight: 26; placeholderText: "Search (/)"; onTextEdited: page.frame.search(text)
                        Keys.onDownPressed: page.start(); Keys.onReturnPressed: page.start(); Keys.onSpacePressed: event => event.accepted = false }
                Text { objectName: "toolSays"; Layout.fillWidth: true; horizontalAlignment: page.frame.chooses ? Text.AlignRight : Text.AlignLeft; elide: Text.ElideRight; textFormat: Text.PlainText
                       text: page.frame.says; color: page.frame.warns ? Theme.warning : Theme.muted; font.pixelSize: 12 }
            }
            Rectangle { visible: head.visible; y: 42; x: 1; width: parent.width - 2; height: 1; color: Theme.line }
            ListView {
                id: list
                objectName: "toolList"
                anchors { fill: parent; topMargin: head.visible ? 47 : 4; bottomMargin: 6; leftMargin: 6; rightMargin: 6 }
                focus: true; activeFocusOnTab: true; clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: page.frame.rows
                onCountChanged: if (currentIndex < 0 && count) currentIndex = 0
                ScrollBar.vertical: ScrollBar {}
                Keys.onPressed: event => {
                    event.accepted = !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier))
                        && !(page.frame.menu.length && event.modifiers & Qt.ShiftModifier && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter))
                    if (!event.accepted) return
                    const at = currentIndex, last = count - 1, screen = Math.max(1, Math.floor(height / 30) - 1)
                    switch (event.key) {
                        case Qt.Key_Up: currentIndex = Math.max(0, at - 1); break
                        case Qt.Key_Down: currentIndex = Math.min(last, at + 1); break
                        case Qt.Key_PageUp: currentIndex = Math.max(0, at - screen); break
                        case Qt.Key_PageDown: currentIndex = Math.min(last, at + screen); break
                        case Qt.Key_Home: currentIndex = Math.min(0, last); break
                        case Qt.Key_End: currentIndex = last; break
                        case Qt.Key_Left: case Qt.Key_Right:
                            if (page.frame.tiles.length) { if (!event.isAutoRepeat) page.frame.nextTile(event.key === Qt.Key_Left ? -1 : 1); break }
                            event.accepted = page.frame.sides.length > 0; if (event.accepted && !event.isAutoRepeat) page.frame.turn(); break
                        case Qt.Key_Space: if (at >= 0) page.frame.tick(model.get(at).key); break
                        case Qt.Key_Return: case Qt.Key_Enter: page.frame.openRow(at); break
                        default: event.accepted = false
                    }
                }
                delegate: Rectangle {
                    id: line
                    required property int index
                    required property string key
                    required property string name
                    required property string about
                    required property string detail
                    required property bool on
                    objectName: "toolRow"
                    width: ListView.view.width; height: 30; radius: 5
                    color: ListView.isCurrentItem && list.activeFocus ? Theme.picked : area.containsMouse ? Theme.hover : "transparent"
                    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: { list.currentIndex = line.index; page.start(); if (page.frame.one) page.frame.tick(line.key) } onDoubleClicked: page.frame.openRow(line.index) }
                    Check { id: mark; x: 8; visible: page.frame.chooses; activeFocusOnTab: false; locked: page.frame.running; on: line.on; onToggled: { list.currentIndex = line.index; page.start(); page.frame.tick(line.key) } }
                    Text { id: called; x: page.frame.chooses ? 38 : 12; width: Math.min(implicitWidth, parent.width * 0.5); anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideMiddle; textFormat: Text.PlainText; text: line.name; color: line.on ? Theme.fg : Theme.muted; font.pixelSize: 13 }
                    Text { anchors { left: called.right; leftMargin: 14; right: weighs.left; rightMargin: 14; verticalCenter: parent.verticalCenter } elide: Text.ElideMiddle; textFormat: Text.PlainText; text: line.about; color: Theme.muted; font.pixelSize: 12 }
                    Text { id: weighs; anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } text: line.detail; color: Theme.muted; font.pixelSize: 12 }
                }
            }
        }
          Rectangle {
            // What comes out of the printer: paper is light in dark mode too.
            objectName: "toolSheet"
            visible: page.frame.hasSheet
            Layout.fillHeight: true; Layout.preferredWidth: letter.advanceWidth * 44 + 40
            radius: 4; color: Theme.paper; border.color: Theme.line
            TextMetrics { id: letter; font { family: Theme.mono; pixelSize: 12 } text: "0" }
            ListView {
                anchors { fill: parent; margins: 14 }
                clip: true; boundsBehavior: Flickable.StopAtBounds
                model: page.frame.hasSheet ? page.frame.sheet : []
                ScrollBar.vertical: ScrollBar {}
                delegate: Text {
                    required property var modelData
                    width: ListView.view.width; textFormat: Text.PlainText; text: modelData.text || " "
                    horizontalAlignment: modelData.center ? Text.AlignHCenter : Text.AlignLeft
                    color: modelData.faint ? Theme.paperFaint : Theme.paperInk
                    font { family: Theme.mono; pixelSize: modelData.size === "big" ? 24 : 12; bold: modelData.bold || modelData.size !== "normal" }
                    topPadding: modelData.size === "tall" ? 4 : 0; bottomPadding: topPadding
                }
            }
          }
        }
        RowLayout {
            spacing: 14
            Item {
                Layout.fillWidth: true; implicitHeight: 34
                Text { objectName: "toolProgress"; visible: page.frame.running; width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText; text: page.frame.progress || "Starting\u2026"; color: Theme.fg; font.pixelSize: 13 }
                Rectangle {
                    visible: page.frame.running; y: 25; width: parent.width; height: 4; radius: 2; color: Theme.button
                    Rectangle { height: 4; radius: 2; color: Theme.accent; width: parent.width * Math.max(0, page.frame.part); Behavior on width { NumberAnimation { duration: 120 } } }
                }
                Text { visible: page.frame.popped && !page.frame.running; width: parent.width; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; text: Theme.keys(page.keysHere); color: Theme.dim; font.pixelSize: 11 }
            }
            Repeater {
                model: page.frame.also
                FlatButton { required property var modelData; objectName: "toolAlso-" + modelData[0]; activeFocusOnTab: true; focused: activeFocus; Keys.onSpacePressed: clicked(); Keys.onReturnPressed: clicked()
                              Layout.preferredHeight: 34; enabledLook: !page.frame.running && !page.frame.reading; text: modelData[1]; hint: modelData[2]
                             onHinted: t => page.hub.set_hint(t); onClicked: { if (!enabledLook) return; page.frame.pressAlso(modelData[0]); page.start() } }
            }
            FlatButton {
                objectName: "toolGo"
                visible: text !== ""
                implicitWidth: Math.max(170, implicit.advanceWidth + 40); implicitHeight: 34; bold: true
                text: page.frame.green; enabledLook: page.frame.can
                base: page.frame.running ? Theme.button : page.frame.removes ? Theme.close : Theme.green
                ink: page.frame.removes && !page.frame.running ? Theme.onColor : Theme.on(base)
                onClicked: { page.frame.go(); page.start() }
                TextMetrics { id: implicit; font { pixelSize: 13; bold: true } text: page.frame.green }
            }
        }
    }
    DropArea {
        id: over
        objectName: "toolDrop"
        anchors.fill: parent
        enabled: page.frame.drops !== "" && !page.frame.running
        onEntered: drag => drag.accepted = drag.hasUrls
        onDropped: drop => { drop.accept(Qt.CopyAction); page.frame.drop(drop.urls); page.start() }
        Rectangle {
            visible: over.containsDrag
            anchors.fill: parent
            color: Qt.alpha(Theme.card, 0.97); border { color: Theme.accent; width: 2 }
            Text { anchors.centerIn: parent; width: parent.width - 60; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; text: page.frame.drops; color: Theme.fg; font { pixelSize: 18; bold: true } }
        }
    }
}
