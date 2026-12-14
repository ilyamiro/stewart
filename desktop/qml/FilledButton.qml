import QtQuick
import QtQuick.Controls

// The button of the main action.
AbstractButton {
    id: button

    implicitWidth: label.implicitWidth + 32
    implicitHeight: 32

    background: ButtonSurface {
        button: button
        radius: height / 2
        color: Theme.accent
    }
    contentItem: Text {
        id: label
        text: button.text
        color: Theme.accentText
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: 13
        font.weight: Font.Medium
    }
}
