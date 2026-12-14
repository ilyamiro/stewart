import QtQuick
import QtQuick.Controls

ToolTip {
    id: tip

    delay: 600
    leftPadding: 10
    rightPadding: 10
    contentItem: Text {
        text: tip.text
        color: Theme.text
        font.pixelSize: 12
    }
    background: Rectangle {
        radius: 8
        color: Theme.focused
    }
}
