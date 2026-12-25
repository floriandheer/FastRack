import QtQuick

// The selected project, the same on the Overview and in its category.
InfoPanel {
    id: panel
    readonly property var tracker: hub.tracker
    source: tracker
    heading: "SELECTED PROJECT"; nothing: "No project selected"
    chosen: !!p.pid
    about: [p.client, p.category].filter(x => x).join(" \u00b7 ")
    canStar: true; starred: !!p.starred
    // With several selected, only what works on all of them.
    moreRows: tracker.selectedIds.length > 1 ? (p.more || []).filter(r => r.several) : p.more || []

    Steps { width: parent.width; project: panel.p; onTicked: (k, on) => panel.tracker.tick(k, on); onOpened: k => panel.tracker.openStep(k); onHinted: t => panel.hub.set_hint(t) }
    Heading { text: "FACTS" }
    Grid {
        columns: 2; columnSpacing: 12; rowSpacing: 3
        Repeater {
            model: { const out = []; for (const f of panel.p.facts || []) out.push(f.label, f.value); return out }
            Text { required property var modelData; required property int index
                   width: index % 2 ? panel.panelWidth - 120 : implicitWidth; wrapMode: Text.Wrap; textFormat: Text.PlainText
                   text: modelData; color: index % 2 ? Theme.fg : Theme.dim; font.pixelSize: 13 }
        }
    }
    Heading { visible: !!panel.p.notes; text: "NOTES" }
    Text { visible: !!panel.p.notes; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.p.notes || ""; color: Theme.muted; font.pixelSize: 13 }
}
