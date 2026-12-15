pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The voice commands of all plugins (or one), with the user's own additions.
Item {
    id: root

    property string plugin: ""

    readonly property var commands: Client.settings.commands ?? []
    property string selected: plugin
    property var entries: []
    property var open: ({}) // key -> expanded; outlives the delegates

    function refilter() {
        const query = search.text.trim().toLowerCase()
        const found = commands.filter(command => {
            if (selected !== "" && command.plugin !== selected)
                return false
            if (query === "")
                return true
            const own = Client.values[command.key + ".phrases"] ?? []
            return [...command.phrases, ...own].some(phrase => phrase.toLowerCase().includes(query))
        })
        // Group by plugin, keeping the order of the commands
        const order = []
        for (const command of found)
            if (!order.includes(command.pluginTitle))
                order.push(command.pluginTitle)
        const result = []
        for (const title of order) {
            result.push({ header: title, key: "header:" + title })
            for (const command of found)
                if (command.pluginTitle === title)
                    result.push({ command: command, key: command.key })
        }
        entries = result
    }
    function toggle(key) {
        const next = Object.assign({}, open)
        next[key] = !next[key]
        open = next
    }

    onPluginChanged: selected = plugin
    onSelectedChanged: refilter()
    onCommandsChanged: refilter()
    Component.onCompleted: refilter()

    readonly property var pluginOptions: {
        const options = [{ value: "", title: "All plugins" }]
        for (const command of commands)
            if (!options.some(option => option.value === command.plugin))
                options.push({ value: command.plugin, title: command.pluginTitle })
        return options
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Entry {
                id: search
                Layout.fillWidth: true
                leftPadding: 36
                placeholderText: "Search commands"
                Accessible.name: "Search commands"
                onTextChanged: root.refilter()

                Icon {
                    anchors.left: parent.left
                    anchors.leftMargin: 13
                    anchors.verticalCenter: parent.verticalCenter
                    name: "search"
                    size: 14
                    color: Theme.faint
                }
            }
            Choice {
                options: root.pluginOptions
                value: root.selected
                onChosen: value => root.selected = value
            }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: root.entries
            spacing: 6
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            reuseItems: false
            ScrollBar.vertical: Scroll { // beside the cards
                parent: root
                x: root.width + 8
                y: list.y
                height: list.height
            }

            delegate: Item {
                id: entry
                required property var modelData

                readonly property bool isHeader: modelData.header !== undefined

                width: ListView.view.width
                height: isHeader ? headerText.implicitHeight + 12 : card.implicitHeight

                Text {
                    id: headerText
                    visible: entry.isHeader
                    y: 12
                    text: entry.modelData.header ?? ""
                    textFormat: Text.PlainText
                    color: Theme.muted
                    font.pixelSize: 13
                    font.weight: Font.DemiBold
                }
                Loader {
                    id: card
                    width: parent.width
                    active: !entry.isHeader
                    sourceComponent: CommandCard {
                        command: entry.modelData.command
                        expanded: root.open[entry.modelData.key] === true
                        onToggled: root.toggle(entry.modelData.key)
                    }
                }
            }
        }
    }

    Text {
        anchors.centerIn: parent
        visible: root.entries.length === 0
        text: "No commands found."
        color: Theme.muted
        font.pixelSize: 13
    }

    component CommandCard: Rectangle {
        id: cmd

        required property var command
        property bool expanded: false
        signal toggled()

        readonly property var own: Client.values[command.key + ".phrases"] ?? []
        readonly property var all: [...command.phrases, ...own]
        readonly property string title: all.length > 0 ? all[0] : command.key
        readonly property int more: Math.max(0, all.length - 1)

        implicitHeight: body.implicitHeight
        radius: Theme.radius
        color: Theme.surface

        ColumnLayout {
            id: body
            width: parent.width
            spacing: 0

            AbstractButton {
                id: head
                Layout.fillWidth: true
                implicitHeight: 46
                text: cmd.title
                Accessible.name: cmd.title
                onClicked: cmd.toggled()
                background: ButtonSurface {
                    button: head
                    radius: Theme.radius
                }
                contentItem: RowLayout {
                    spacing: 8
                    Text {
                        Layout.fillWidth: true
                        Layout.leftMargin: 16
                        text: head.text
                        textFormat: Text.PlainText
                        color: Theme.text
                        font.pixelSize: 14
                        elide: Text.ElideRight
                    }
                    Text {
                        visible: cmd.more > 0
                        text: "+" + cmd.more + (cmd.more === 1 ? " more phrase" : " more phrases")
                        color: Theme.muted
                        font.pixelSize: 12
                    }
                    Icon {
                        Layout.rightMargin: 14
                        name: cmd.expanded ? "chevron-down" : "chevron-right"
                        size: 16
                        color: Theme.faint
                    }
                }
            }

            Loader {
                Layout.fillWidth: true
                active: cmd.expanded
                visible: active
                sourceComponent: Item {
                    implicitHeight: details.implicitHeight + 20

                    ColumnLayout {
                        id: details
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.leftMargin: 16
                        anchors.rightMargin: 16
                        y: 4
                        spacing: 14

                        Caption { text: "Phrases" }
                        Chips { items: cmd.command.phrases }
                        StringList {
                            Layout.fillWidth: true
                            items: cmd.own
                            placeholder: "Add a phrase…"
                            onEdited: items => Client.setValue(cmd.command.key + ".phrases", items)
                        }

                        Caption { text: "Synonyms" }
                        Chips { items: cmd.command.synonyms }
                        StringList {
                            Layout.fillWidth: true
                            items: Client.values[cmd.command.key + ".synonyms"] ?? []
                            placeholder: "word: synonym, synonym"
                            onEdited: items => Client.setValue(cmd.command.key + ".synonyms", items)
                        }

                        Caption { text: "Answers" }
                        Chips { items: cmd.command.responses }
                        StringList {
                            Layout.fillWidth: true
                            items: Client.values[cmd.command.key + ".responses"] ?? []
                            placeholder: "Add an answer…"
                            onEdited: items => Client.setValue(cmd.command.key + ".responses", items)
                        }

                        Caption {
                            visible: (cmd.command.links ?? []).length > 0
                            text: "Followed by"
                        }
                        Chips { items: cmd.command.links ?? [] }
                    }
                }
            }
        }
    }

    component Caption: Text {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        color: Theme.muted
        font.pixelSize: 12
        font.weight: Font.DemiBold
    }

    // Built-in entries, which cannot be removed
    component Chips: Flow {
        id: chips
        property var items: []
        Layout.fillWidth: true
        Layout.topMargin: -8
        visible: items.length > 0
        spacing: 6

        Repeater {
            model: chips.items
            delegate: Rectangle {
                id: chip
                required property string modelData
                implicitWidth: Math.min(text.implicitWidth + 20, chips.width)
                implicitHeight: 28
                radius: 8
                color: Theme.raised
                Text {
                    id: text
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    verticalAlignment: Text.AlignVCenter
                    text: chip.modelData
                    textFormat: Text.PlainText
                    color: Theme.muted
                    font.pixelSize: 13
                    elide: Text.ElideRight
                }
            }
        }
    }
}
