import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A quiet button showing what is chosen, with a menu above it to change that.
AbstractButton {
    id: picker

    required property Popup menu

    implicitWidth: row.implicitWidth + 24
    implicitHeight: 32
    onClicked: menu.visible ? menu.close() : menu.open()

    background: ButtonSurface {
        button: picker
        radius: height / 2
        color: picker.menu.visible ? Theme.raised : "transparent"
    }
    contentItem: Item {
        RowLayout {
            id: row
            anchors.centerIn: parent
            spacing: 5
            Text {
                text: picker.text
                color: Theme.muted
                font.pixelSize: 13
            }
            Icon {
                name: "chevron-down"
                size: 13
                color: Theme.faint
            }
        }
    }
}
