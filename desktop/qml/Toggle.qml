import QtQuick
import QtQuick.Controls

// A switch; the owner sets `on` from the stored value and reacts to clicked().
AbstractButton {
    id: toggle

    property bool on: false

    implicitWidth: 42
    implicitHeight: 24
    Accessible.role: Accessible.CheckBox
    Accessible.checked: on

    background: Rectangle {
        radius: 12
        color: toggle.on ? Theme.accent : Theme.track
        Behavior on color { ColorAnimation { duration: 140 } }
    }
    contentItem: Item {
        Item { // the centre of the thumb
            x: toggle.on ? 30 : 12
            y: 12
            Behavior on x { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }

            Rectangle {
                anchors.centerIn: parent
                width: 36
                height: 36
                radius: 18
                color: toggle.on ? Theme.accent : Theme.text
                opacity: toggle.down || toggle.visualFocus ? 0.24 : toggle.hovered ? 0.1 : 0
                Behavior on opacity { NumberAnimation { duration: 120 } }
            }
            Rectangle {
                anchors.centerIn: parent
                width: toggle.down ? 20 : toggle.on ? 18 : 14
                height: width
                radius: width / 2
                color: toggle.on ? Theme.accentText : Theme.text
                Behavior on width { NumberAnimation { duration: 120 } }
            }
        }
    }
}
