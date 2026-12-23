import QtQuick
import QtQuick.Controls

// A combobox. `value` is the shown text; picked(text) reports a choice or typed text.
ComboBox {
    id: box
    property string value
    property bool typed: false
    signal picked(string text)
    editable: typed
    implicitHeight: 30
    font { family: "Segoe UI"; pixelSize: 13 }
    palette.dark: Theme.light ? Theme.off : "#c8c9cb"       // the arrows
    function sync() {
        const i = model ? Array.from(model).findIndex(x => String(x) === value) : -1
        currentIndex = i
        if (typed && editText !== value) editText = value
    }
    onValueChanged: sync()
    onModelChanged: sync()
    Component.onCompleted: sync()
    displayText: value
    onActivated: i => picked(String(textAt(i)))
    onEditTextChanged: if (typed && activeFocus && editText !== value) picked(editText)
    background: Rectangle { color: Theme.field; radius: 5; border.color: box.activeFocus ? Theme.accent : Theme.line }
    contentItem: TextInput {
        leftPadding: 9
        verticalAlignment: Text.AlignVCenter
        readOnly: !box.typed
        enabled: box.typed
        clip: true
        text: box.typed ? box.editText : box.displayText
        color: Theme.fg
        font: box.font
    }
    delegate: ItemDelegate {
        id: option
        required property var modelData
        required property int index
        width: box.width; height: 28
        highlighted: box.highlightedIndex === index
        contentItem: Text { text: option.modelData; color: Theme.fg; font: box.font; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { color: option.highlighted ? Theme.picked : Theme.card }
    }
    popup: Popup {
        y: box.height
        width: Math.max(box.width, 160)
        height: Math.min(contentItem.implicitHeight + 2, 320)
        padding: 1
        contentItem: ListView { clip: true; implicitHeight: contentHeight; model: box.popup.visible ? box.delegateModel : null; currentIndex: box.highlightedIndex; ScrollBar.vertical: ScrollBar {} }
        background: Rectangle { color: Theme.card; border.color: Theme.line }
    }
}
