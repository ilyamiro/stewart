pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Shows the agent's model and switches it.
AbstractButton {
    id: picker

    readonly property var models: Client.status.models ?? []
    readonly property string current: Client.status.agent ?? ""

    implicitWidth: row.implicitWidth + 20
    implicitHeight: 30
    enabled: models.length > 0
    text: models.find(model => model.value === current)?.title ?? current
    Accessible.name: "Model: " + text
    onClicked: popup.visible ? popup.close() : popup.open()

    background: Rectangle {
        radius: 8
        color: picker.hovered || picker.visualFocus || popup.visible ? Theme.hover : "transparent"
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

    Popup {
        id: popup
        y: -height - 6
        width: 270
        height: Math.min(list.contentHeight + 12, 380)
        padding: 6
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        onOpened: list.positionViewAtIndex(Math.max(0, list.currentIndex), ListView.Center)

        background: Rectangle {
            radius: Theme.radius
            color: Theme.surface
            border.color: Theme.border
        }
        contentItem: ListView {
            id: list
            model: picker.models
            currentIndex: picker.models.findIndex(model => model.value === picker.current)
            boundsBehavior: Flickable.StopAtBounds
            clip: true

            delegate: AbstractButton {
                id: option
                required property var modelData
                width: ListView.view.width
                implicitHeight: 32
                text: modelData.title
                onClicked: {
                    Client.setValue("plugins.antigravity.model", modelData.value)
                    popup.close()
                }
                background: Rectangle {
                    radius: 6
                    color: option.hovered || option.visualFocus ? Theme.hover : "transparent"
                }
                contentItem: RowLayout {
                    Text {
                        Layout.fillWidth: true
                        Layout.leftMargin: 10
                        text: option.text
                        color: Theme.text
                        font.pixelSize: 13
                        elide: Text.ElideRight
                    }
                    Icon {
                        Layout.rightMargin: 8
                        visible: option.modelData.value === picker.current
                        name: "check"
                        size: 14
                        color: Theme.accent
                    }
                }
            }
        }
    }
}
