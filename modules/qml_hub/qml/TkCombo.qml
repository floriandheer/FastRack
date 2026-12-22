import QtQuick

Pick {
    id: item
    property var w
    property bool off: false
    property var options: []
    enabled: !off
    opacity: off ? 0.55 : 1
    model: options
    activeFocusOnTab: true
    // Typing changes the value; a choice from the list is a selection.
    property bool choosing: false
    onActivated: i => { choosing = true; w.chosen(String(textAt(i))); choosing = false }
    onPicked: text => { if (!choosing && typed && text !== value) w.typed(text) }
}
