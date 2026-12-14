pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Shows the agent's model and switches it.
AbstractButton {
    id: picker

    readonly property var models: Client.status.models ?? []
    readonly property string current: Client.status.agent ?? ""

    implicitWidth: row.implicitWidth + 24
    implicitHeight: 32
    enabled: models.length > 0
    text: models.find(model => model.value === current)?.title ?? current
    Accessible.name: "Model: " + text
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
        width: 270
        height: Math.min(list.contentHeight + 12, 380)
        transformOrigin: Popup.BottomLeft
        onOpened: list.positionViewAtIndex(Math.max(0, list.currentIndex), ListView.Center)

        contentItem: ListView {
            id: list
            model: picker.models
            currentIndex: picker.models.findIndex(model => model.value === picker.current)
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: Scroll {}

            delegate: MenuOption {
                required property var modelData
                width: ListView.view.width
                text: modelData.title
                current: modelData.value === picker.current
                onClicked: {
                    Client.setValue("plugins.antigravity.model", modelData.value)
                    popup.close()
                }
            }
        }
    }
}
