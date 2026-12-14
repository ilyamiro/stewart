pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A quiet button that opens a list of titles above it to choose from.
AbstractButton {
    id: picker

    property var options: []
    property int currentIndex: -1
    property int menuWidth: 220
    signal picked(int index)

    implicitWidth: row.implicitWidth + 24
    implicitHeight: 32
    enabled: options.length > 0
    onClicked: popup.visible ? popup.close() : popup.open()

    background: ButtonSurface {
        button: picker
        radius: height / 2
        color: popup.visible ? Theme.raised : "transparent"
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
                visible: picker.enabled
                name: "chevron-down"
                size: 13
                color: Theme.faint
            }
        }
    }

    PopupMenu {
        id: popup
        y: -height - 6
        width: picker.menuWidth
        height: Math.min(list.contentHeight + 12, 380)
        transformOrigin: Popup.BottomLeft
        onOpened: list.positionViewAtIndex(Math.max(0, list.currentIndex), ListView.Center)

        contentItem: ListView {
            id: list
            model: picker.options
            currentIndex: picker.currentIndex
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: Scroll {}

            delegate: MenuOption {
                required property string modelData
                required property int index
                width: ListView.view.width
                text: modelData
                current: index === picker.currentIndex
                onClicked: {
                    popup.close()
                    picker.picked(index)
                }
            }
        }
    }
}
