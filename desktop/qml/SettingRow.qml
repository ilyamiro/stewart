pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// One setting: its title and description with the control fitting its type.
Item {
    id: row

    required property var field

    readonly property var value: Client.values[field.key]
    readonly property bool isList: field.type === "list"
    readonly property bool isFigure: field.key === "desktop.figure"
    readonly property bool hasDefault: Client.defaults !== undefined && field.key in Client.defaults
    readonly property bool modified: hasDefault && JSON.stringify(value) !== JSON.stringify(Client.defaults[field.key])
    readonly property var options: {
        const options = [...(field.options ?? [])]
        for (const extra of (Client.status[field.optionsFrom] ?? []))
            if (!options.some(option => option.value === extra.value))
                options.push(extra)
        return options
    }
    readonly property bool active: hover.hovered || row.activeFocus || resetButton.activeFocus

    function set(value) {
        Client.setValue(field.key, value)
    }

    implicitHeight: column.height + 28
    height: implicitHeight
    activeFocusOnTab: false

    HoverHandler { id: hover }

    Column {
        id: column
        x: 16
        y: 14
        width: Math.max(0, row.width - 32)
        spacing: 10

        Item {
            width: column.width
            height: Math.max(labels.height, controls.height)

            Column {
                id: labels
                anchors.left: parent.left
                anchors.right: controls.left
                anchors.rightMargin: controls.width > 0 ? 12 : 0
                anchors.verticalCenter: parent.verticalCenter
                spacing: 3

                Text {
                    width: parent.width
                    text: row.field.title
                    textFormat: Text.PlainText
                    color: Theme.text
                    font.pixelSize: 14
                    wrapMode: Text.Wrap
                }
                Text {
                    width: parent.width
                    visible: text !== ""
                    text: row.field.description ?? ""
                    textFormat: Text.PlainText
                    color: Theme.muted
                    font.pixelSize: 12
                    lineHeight: 1.2
                    wrapMode: Text.Wrap
                }
            }

            Row {
                id: controls
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 12

                IconButton {
                    id: resetButton
                    anchors.verticalCenter: parent.verticalCenter
                    iconName: "reset"
                    iconSize: 14
                    implicitWidth: 26
                    implicitHeight: 26
                    text: "Reset to default"
                    visible: row.modified
                    opacity: row.active ? 1 : 0
                    enabled: row.modified
                    onClicked: row.set(Client.defaults[row.field.key])
                }

                Loader {
                    anchors.verticalCenter: parent.verticalCenter
                    active: !row.isList && !row.isFigure
                    sourceComponent: {
                        switch (row.field.type) {
                        case "switch": return toggle
                        case "choice": return choice
                        case "number": return number
                        default: return entry
                        }
                    }
                }
            }
        }

        Loader {
            width: column.width
            active: row.isList
            visible: active
            sourceComponent: StringList {
                items: row.value
                placeholder: "Add…"
                onEdited: items => row.set(items)
            }
        }

        Loader {
            width: column.width
            active: row.isFigure
            visible: active
            sourceComponent: FigurePicker {
                options: row.options
                value: row.value
                onChosen: value => row.set(value)
            }
        }
    }

    Component {
        id: toggle
        Toggle {
            on: row.value === true
            Accessible.name: row.field.title
            onClicked: row.set(!on)
        }
    }
    Component {
        id: choice
        Choice {
            options: row.options
            value: row.value
            custom: row.field.custom ?? false
            Accessible.name: row.field.title
            onChosen: value => row.set(value)
        }
    }
    Component {
        id: number
        NumberBox {
            value: Number(row.value ?? 0)
            min: row.field.min ?? -Infinity
            max: row.field.max ?? Infinity
            step: row.field.step ?? 1
            whole: row.field.whole ?? false
            unit: row.field.unit ?? ""
            Accessible.name: row.field.title
            onEdited: value => row.set(value)
        }
    }
    Component {
        id: entry
        Entry {
            id: text
            readonly property string stored: String(row.value ?? "")

            function showStored() { // from its beginning
                if (!activeFocus) {
                    text.text = stored
                    cursorPosition = 0
                }
            }

            implicitWidth: 240
            Accessible.name: row.field.title
            Component.onCompleted: showStored()
            onActiveFocusChanged: showStored()
            onEditingFinished: if (text.text !== stored) row.set(text.text)

            Connections {
                target: Client
                function onValuesChanged() { text.showStored() }
            }
        }
    }
}
