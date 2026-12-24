import QtQuick
import QtQuick.Window

// What a tool has instead of the hub's window (toolhost.py). It never shows: it is where questions go before there is a window.
Window {
    id: root
    required property var tool
    width: 480; height: 200
    x: Screen.virtualX + (Screen.width - width) / 2
    y: Screen.virtualY + (Screen.height - height) / 2
    Binding { target: Theme; property: "light"; value: root.tool.light }
    Binding { target: Theme; property: "mac"; value: root.tool.mac }
    // Made anew each time: Windows destroys it along with the window it was over.
    Loader { active: root.tool.dialogs.over !== null; sourceComponent: QuestionWindow { dialogs: root.tool.dialogs } }
}
