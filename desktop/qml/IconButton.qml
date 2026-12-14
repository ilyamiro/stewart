import QtQuick
import QtQuick.Controls

AbstractButton {
    id: button

    required property string iconName
    property int iconSize: 16
    property color iconColor: hovered ? Theme.text : Theme.muted

    implicitWidth: 30
    implicitHeight: 30
    Accessible.name: text
    ToolTip.text: text
    ToolTip.visible: hovered && text !== ""
    ToolTip.delay: 600

    background: Rectangle {
        radius: 8
        color: button.hovered || button.visualFocus ? Theme.hover : "transparent"
    }
    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: button.iconName
            size: button.iconSize
            color: button.iconColor
        }
    }
}
