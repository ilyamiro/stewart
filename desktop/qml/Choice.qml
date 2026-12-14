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
    implicitHeight: 34
    text: match ? match.title : empty ? "Not set" : String(value)
    Accessible.name: text
    onClicked: popup.visible ? popup.close() : popup.open()

    background: ButtonSurface {
        button: choice
        color: popup.visible ? Theme.focused : Theme.raised
    }
    contentItem: Item {
        Text {
            id: label
            anchors.left: parent.left
            anchors.leftMargin: 12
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

    PopupMenu {
        id: popup

        readonly property real below: choice.Window.height - choice.mapToItem(null, 0, choice.height).y
        readonly property bool up: below < height + 12

        x: choice.width - width
        y: up ? -height - 4 : choice.height + 4
        width: Math.max(choice.width, 200)
        height: Math.min(column.implicitHeight + 12, 300)
        transformOrigin: up ? Popup.BottomRight : Popup.TopRight
        onOpened: if (choice.custom) other.forceActiveFocus()
        onClosed: other.clear()

        contentItem: Flickable {
            contentHeight: column.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: Scroll {}

            Column {
                id: column
                width: parent.width
                spacing: 0

                Repeater {
                    model: choice.options

                    delegate: MenuOption {
                        required property var modelData
                        width: column.width
                        text: modelData.title
                        current: modelData.value === choice.value
                        onClicked: {
                            choice.chosen(modelData.value)
                            popup.close()
                        }
                    }
                }

                Entry {
                    id: other
                    visible: choice.custom
                    width: parent.width
                    height: visible ? 34 : 0
                    fill: Theme.surface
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
