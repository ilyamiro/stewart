import QtQuick
import QtQuick.Controls

// The background of a button, which gets lighter under the pointer and more so when pressed.
Rectangle {
    id: surface

    required property AbstractButton button

    color: "transparent"
    radius: Theme.controlRadius

    Rectangle {
        anchors.fill: parent
        radius: surface.radius
        color: Theme.text
        opacity: surface.button.down || surface.button.visualFocus ? 0.14 : surface.button.hovered ? 0.07 : 0
        Behavior on opacity { NumberAnimation { duration: 120 } }
    }
}
