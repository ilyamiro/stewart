pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Edits a list of strings as removable chips plus a field to add one.
ColumnLayout {
    id: list

    property var items: []
    property string placeholder: ""
    property bool deletable: true
    signal edited(var items)

    readonly property var current: items ?? []

    function add() {
        const text = field.text.trim()
        if (text === "")
            return
        if (!current.includes(text))
            edited([...current, text])
        field.clear()
    }

    spacing: 8

    Flow {
        Layout.fillWidth: true
        visible: list.current.length > 0
        spacing: 6

        Repeater {
            model: list.current

            delegate: Rectangle {
                id: chip
                required property string modelData
                required property int index

                implicitWidth: Math.min(row.implicitWidth + 20, list.width)
                implicitHeight: 28
                radius: 7
                color: Theme.hover

                RowLayout {
                    id: row
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: list.deletable ? 4 : 10
                    spacing: 2

                    Text {
                        Layout.fillWidth: true
                        text: chip.modelData
                        textFormat: Text.PlainText
                        color: Theme.text
                        font.pixelSize: 13
                        elide: Text.ElideRight
                    }
                    IconButton {
                        visible: list.deletable
                        iconName: "x"
                        iconSize: 12
                        implicitWidth: 20
                        implicitHeight: 20
                        text: "Remove " + chip.modelData
                        ToolTip.visible: false
                        onClicked: list.edited(list.current.filter((_, i) => i !== chip.index))
                    }
                }
            }
        }
    }

    Entry {
        id: field
        Layout.fillWidth: true
        placeholderText: list.placeholder
        Accessible.name: list.placeholder
        onAccepted: list.add()
    }
}
