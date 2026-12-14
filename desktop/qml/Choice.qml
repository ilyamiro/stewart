pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A dropdown over [{value, title}]; with `custom` other values can be typed.
AbstractButton {
    id: choice

    property var options: []
    property var value
    property bool custom: false
    signal chosen(var value)

    readonly property bool empty: value === undefined || value === null || String(value) === ""
    readonly property var match: options.find(option => option.value === value)

    implicitWidth: Math.max(120, Math.min(260, label.implicitWidth + 50))
    implicitHeight: 32
    text: match ? match.title : empty ? "Not set" : String(value)
    Accessible.name: text
    onClicked: popup.visible ? popup.close() : popup.open()

    background: Rectangle {
        radius: 8
        color: Theme.background
        border.color: choice.visualFocus || choice.hovered || popup.visible ? Theme.accent : Theme.border
    }
    contentItem: Item {
        Text {
            id: label
            anchors.left: parent.left
            anchors.leftMargin: 10
            anchors.right: chevron.left
            anchors.rightMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            text: choice.text
            textFormat: Text.PlainText
            color: choice.empty && !choice.match ? Theme.faint : Theme.text
            font.pixelSize: 13
            elide: Text.ElideRight
        }
        Icon {
            id: chevron
            anchors.right: parent.right
            anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            name: "chevron-down"
            size: 14
            color: Theme.faint
        }
    }

    Popup {
        id: popup

        readonly property real below: choice.Window.height - choice.mapToItem(null, 0, choice.height).y
        readonly property bool up: below < height + 12

        x: choice.width - width
        y: up ? -height - 4 : choice.height + 4
        width: Math.max(choice.width, 200)
        height: Math.min(column.implicitHeight + 12, 300)
        padding: 6
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        onOpened: if (choice.custom) other.forceActiveFocus()
        onClosed: other.clear()

        background: Rectangle {
            radius: Theme.radius
            color: Theme.surface
            border.color: Theme.border
        }
        contentItem: Flickable {
            contentHeight: column.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: ScrollBar {}

            Column {
                id: column
                width: parent.width
                spacing: 0

                Repeater {
                    model: choice.options

                    delegate: AbstractButton {
                        id: option
                        required property var modelData
                        readonly property bool current: modelData.value === choice.value

                        width: column.width
                        implicitHeight: 32
                        text: modelData.title
                        onClicked: {
                            choice.chosen(modelData.value)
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
                                textFormat: Text.PlainText
                                color: Theme.text
                                font.pixelSize: 13
                                elide: Text.ElideRight
                            }
                            Icon {
                                Layout.rightMargin: 8
                                visible: option.current
                                name: "check"
                                size: 14
                                color: Theme.accent
                            }
                        }
                    }
                }

                Entry {
                    id: other
                    visible: choice.custom
                    width: parent.width
                    height: visible ? 32 : 0
                    placeholderText: "Other value…"
                    Accessible.name: "Other value"
                    onAccepted: {
                        const typed = text.trim()
                        if (typed === "")
                            return
                        choice.chosen(typed)
                        popup.close()
                    }
                }
            }
        }
    }
}
