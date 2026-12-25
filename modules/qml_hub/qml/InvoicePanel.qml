import QtQuick

// The invoice that is selected in Business > Outgoing (invoice_panel.py).
InfoPanel {
    id: panel
    heading: "SELECTED INVOICE"; nothing: "Select an invoice to see what it is and what you can do with it."
    chosen: !!p.name
    about: p.about || ""

    Heading { text: "FACTS" }
    Grid {
        columns: 2; columnSpacing: 12; rowSpacing: 3
        Repeater {
            model: { const out = []; for (const f of panel.p.facts || []) out.push(f.label, f.value); return out }
            Text { required property var modelData; required property int index
                   width: index % 2 ? panel.panelWidth - 140 : 92; wrapMode: Text.Wrap; textFormat: Text.PlainText
                   text: modelData; color: index % 2 ? panel.p.warns && panel.p.facts[(index - 1) / 2].label === "File" ? Theme.warning : Theme.fg : Theme.dim; font.pixelSize: 13 }
        }
    }
    Heading { visible: lines.count > 0; text: "FOR" }
    Repeater {
        id: lines
        model: panel.p.lines || []
        Item {
            required property var modelData
            width: panel.panelWidth - 36; height: what.height
            Text { id: what; width: parent.width - amount.width - 12; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: parent.modelData.text; color: Theme.fg; font.pixelSize: 13 }
            Text { id: amount; anchors.right: parent.right; text: parent.modelData.amount; color: Theme.muted; font.pixelSize: 13 }
        }
    }
    Heading { visible: !!panel.p.notes; text: "NOTES" }
    Text { visible: !!panel.p.notes; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: panel.p.notes || ""; color: Theme.muted; font.pixelSize: 13 }
}
