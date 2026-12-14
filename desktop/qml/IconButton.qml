import QtQuick
import QtQuick.Controls

AbstractButton {
    id: button

    required property string iconName
    property int iconSize: 16
    property color iconColor: hovered ? Theme.text : Theme.muted
    property bool tip: true

    implicitWidth: 32
    implicitHeight: 32
    Accessible.name: text

    Tip {
        visible: button.tip && button.hovered && button.text !== ""
        text: button.text
    }

    background: ButtonSurface {
        button: button
        radius: height / 2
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
