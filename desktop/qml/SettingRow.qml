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

    implicitHeight: column.implicitHeight + 28
    activeFocusOnTab: false

    HoverHandler { id: hover }

    ColumnLayout {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3

                Text {
                    Layout.fillWidth: true
                    text: row.field.title
                    textFormat: Text.PlainText
                    color: Theme.text
                    font.pixelSize: 14
                    wrapMode: Text.Wrap
                }
                Text {
                    Layout.fillWidth: true
                    visible: text !== ""
                    text: row.field.description ?? ""
                    textFormat: Text.PlainText
                    color: Theme.muted
                    font.pixelSize: 12
                    lineHeight: 1.2
                    wrapMode: Text.Wrap
                }
            }

            IconButton {
                id: resetButton
                Layout.alignment: Qt.AlignVCenter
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
                Layout.alignment: Qt.AlignVCenter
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

        Loader {
            Layout.fillWidth: true
            active: row.isList
            visible: active
            sourceComponent: StringList {
                items: row.value
                placeholder: "Add…"
                onEdited: items => row.set(items)
            }
        }

        Loader {
            Layout.fillWidth: true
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
