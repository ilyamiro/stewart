import QtQuick
import QtQuick.Controls

ScrollBar {
    id: bar

    visible: size < 1
    contentItem: Rectangle {
        implicitWidth: 6
        radius: 3
        color: Theme.track
        opacity: bar.active ? 1 : 0.5
        Behavior on opacity { NumberAnimation { duration: 160 } }
    }
}
