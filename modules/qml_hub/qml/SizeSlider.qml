import QtQuick
import QtQuick.Controls

// The small "Size" slider above a list or grid.
Slider {
    id: slider
    stepSize: 5; focusPolicy: Qt.NoFocus
    implicitWidth: 80; implicitHeight: 20
    padding: 0
    background: Rectangle {
        y: (slider.height - height) / 2
        width: slider.width; height: 3; radius: 1.5; color: Theme.line
        Rectangle { width: slider.visualPosition * parent.width; height: 3; radius: 1.5; color: Theme.muted }
    }
    handle: Rectangle {
        x: slider.visualPosition * (slider.width - width); y: (slider.height - height) / 2
        width: 12; height: 12; radius: 6
        color: slider.pressed || slider.hovered ? Theme.strong : Theme.light ? Theme.muted : "#c9d1d9"
    }
}
