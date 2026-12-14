import QtQuick
import QtQuick.Controls

TextField {
    id: entry

    property color fill: Theme.raised

    implicitHeight: 34
    leftPadding: 12
    rightPadding: 12
    verticalAlignment: TextInput.AlignVCenter
    color: Theme.text
    placeholderTextColor: Theme.faint
    selectionColor: Theme.accent
    selectedTextColor: Theme.accentText
    font.pixelSize: 13
    selectByMouse: true

    background: Rectangle {
        radius: Theme.controlRadius
        color: entry.activeFocus ? Theme.focused : entry.fill
        Behavior on color { ColorAnimation { duration: 120 } }
    }
}
