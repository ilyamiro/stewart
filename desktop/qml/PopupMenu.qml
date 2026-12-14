import QtQuick
import QtQuick.Controls
import QtQuick.Effects

// A popup floating above everything else; filled with MenuOptions.
Popup {
    padding: 6
    focus: true // Escape closes it, and not what is below
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 }
        NumberAnimation { property: "scale"; from: 0.95; to: 1; duration: 160; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; to: 0; duration: 90 }
    }

    background: Item {
        RectangularShadow {
            anchors.fill: parent
            radius: 14
            blur: 28
            offset.y: 8
            color: "#80000000"
        }
        Rectangle {
            anchors.fill: parent
            radius: 14
            color: Theme.raised
        }
    }
}
