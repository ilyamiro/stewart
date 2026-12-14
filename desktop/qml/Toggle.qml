import QtQuick
import QtQuick.Controls

// A switch; the owner sets `on` from the stored value and reacts to clicked().
AbstractButton {
    id: toggle

    property bool on: false

    implicitWidth: 36
    implicitHeight: 20
    Accessible.role: Accessible.CheckBox
    Accessible.checked: on

    background: Rectangle {
        radius: 10
        color: toggle.on ? Theme.accent : Theme.border
        border.width: toggle.visualFocus ? 2 : 0
        border.color: Theme.text
    }
    contentItem: Item {
        Rectangle {
            width: 14
            height: 14
            radius: 7
            y: 3
            x: toggle.on ? 19 : 3
            color: toggle.on ? Theme.accentText : Theme.muted
            Behavior on x { NumberAnimation { duration: 120 } }
        }
    }
}
