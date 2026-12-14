import QtQuick
import QtQuick.Controls

TextField {
    id: entry

    implicitHeight: 32
    leftPadding: 10
    rightPadding: 10
    verticalAlignment: TextInput.AlignVCenter
    color: Theme.text
    placeholderTextColor: Theme.faint
    selectionColor: Theme.accent
    selectedTextColor: Theme.accentText
    font.pixelSize: 13
    selectByMouse: true

    background: Rectangle {
        radius: 8
        color: Theme.background
        border.color: entry.activeFocus ? Theme.accent : Theme.border
    }
}
