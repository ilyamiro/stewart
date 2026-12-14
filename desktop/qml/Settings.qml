pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The settings screen: pages of settings, the plugins and the voice commands.
Rectangle {
    id: settings

    signal closed()

    readonly property var pages: Client.settings.pages ?? []
    readonly property bool narrow: width < 720
    readonly property int margin: narrow ? 16 : 32
    readonly property real columnWidth: Math.min(720, width - (narrow ? 56 : 260) - 2 * margin)
    readonly property bool loaded: Client.settings.pages !== undefined

    property string page: "" // an id of a page, "plugins" or "commands"; "" = the first
    property string commandsPlugin: ""
    property bool restarting: false
    property bool wentDown: false

    readonly property string current: page !== "" ? page : pages.length > 0 ? pages[0].id : "plugins"
    readonly property var currentPage: pages.find(p => p.id === current)
    readonly property bool onCommands: current === "commands"
    readonly property string pageTitle: current === "plugins" ? "Plugins" : onCommands ? "Commands" : currentPage?.title ?? ""
    readonly property string pageDescription: current === "plugins" ? "Switch plugins on or off and tune them."
        : onCommands ? "What Stewart understands, and your own phrases for it." : currentPage?.description ?? ""
    readonly property bool restartBar: (Client.restartNeeded && Client.connected) || restarting

    readonly property var icons: ({ general: "sliders", listening: "mic", voice: "volume", startup: "power" })

    function open(id) {
        page = id
        flick.contentY = 0
        if (Client.settingsError !== "")
            Client.loadSettings() // without the error
    }

    color: Theme.background
    focus: true
    Component.onCompleted: {
        Client.loadSettings()
        forceActiveFocus()
    }

    Connections {
        target: Client
        function onConnectedChanged() {
            Client.loadSettings()
            if (!Client.connected)
                settings.wentDown = true
            else if (settings.wentDown) {
                settings.wentDown = false
                settings.restarting = false
            }
        }
    }

    // Escape closes unless a text field is being edited (popups take it themselves)
    Keys.onEscapePressed: event => {
        const item = Window.activeFocusItem
        if (item && item.selectedText !== undefined)
            settings.forceActiveFocus()
        else
            settings.closed()
        event.accepted = true
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: settings.narrow ? 56 : 260
            color: Theme.sidebar
            clip: true

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                anchors.topMargin: 0
                spacing: 2

                NavButton {
                    Layout.preferredHeight: 52
                    Layout.topMargin: 0
                    label: "Back"
                    iconName: "arrow-left"
                    onClicked: settings.closed()
                }

                Repeater {
                    model: settings.pages

                    delegate: NavButton {
                        required property var modelData
                        label: modelData.title
                        iconName: settings.icons[modelData.id] ?? "sliders"
                        current: settings.current === modelData.id
                        onClicked: settings.open(modelData.id)
                    }
                }
                NavButton {
                    label: "Plugins"
                    iconName: "blocks"
                    current: settings.current === "plugins"
                    onClicked: settings.open("plugins")
                }
                NavButton {
                    label: "Commands"
                    iconName: "terminal"
                    current: settings.onCommands
                    onClicked: {
                        settings.commandsPlugin = ""
                        settings.open("commands")
                    }
                }
                Item { Layout.fillHeight: true }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                Text {
                    anchors.centerIn: parent
                    visible: !settings.loaded && Client.settingsError === ""
                    text: "Loading settings…"
                    color: Theme.muted
                    font.pixelSize: 14
                }

                Flickable {
                    id: flick
                    anchors.fill: parent
                    visible: settings.loaded && !settings.onCommands
                    contentWidth: width
                    contentHeight: pageColumn.implicitHeight + 2 * settings.margin
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    ScrollBar.vertical: ScrollBar { implicitWidth: 8 }

                    ColumnLayout {
                        id: pageColumn
                        x: Math.max(0, (flick.width - width) / 2)
                        y: settings.margin
                        width: settings.columnWidth
                        spacing: 28

                        PageTitle {}

                        Repeater {
                            model: settings.current === "plugins" || !settings.currentPage ? [] : settings.currentPage.groups
                            delegate: SettingGroup {
                                required property var modelData
                                Layout.fillWidth: true
                                title: modelData.title ?? ""
                                fields: modelData.fields
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            Repeater {
                                model: settings.current === "plugins" ? Client.settings.plugins ?? [] : []
                                delegate: PluginCard {
                                    required property var modelData
                                    plugin: modelData
                                    Layout.fillWidth: true
                                    onCommandsRequested: id => {
                                        settings.commandsPlugin = id
                                        settings.open("commands")
                                    }
                                }
                            }
                        }
                    }
                }

                ColumnLayout {
                    visible: settings.loaded && settings.onCommands
                    x: Math.max(0, (parent.width - width) / 2)
                    y: settings.margin
                    width: settings.columnWidth
                    height: parent.height - settings.margin
                    spacing: 16

                    PageTitle {}
                    CommandList {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        plugin: settings.commandsPlugin
                    }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: bars.implicitHeight + (bars.visibleChildren.length > 0 ? 28 : 0)

                ColumnLayout {
                    id: bars
                    y: 12
                    x: Math.max(0, (parent.width - width) / 2)
                    width: settings.columnWidth
                    spacing: 8

                    Bar {
                        visible: Client.settingsError !== ""
                        message: Client.settingsError
                        messageColor: Theme.error
                    }
                    Bar {
                        visible: settings.restartBar
                        message: settings.restarting ? "Restarting Stewart…" : "Some changes apply after a restart."
                        action: settings.restarting ? "" : "Restart now"
                        onActivated: {
                            settings.restarting = true
                            settings.wentDown = false
                            Client.restartStewart()
                        }
                    }
                }
            }
        }
    }

    component PageTitle: ColumnLayout {
        Layout.fillWidth: true
        spacing: 4

        Text {
            Layout.fillWidth: true
            text: settings.pageTitle
            textFormat: Text.PlainText
            color: Theme.text
            font.pixelSize: 22
            font.weight: Font.DemiBold
        }
        Text {
            Layout.fillWidth: true
            visible: text !== ""
            text: settings.pageDescription
            textFormat: Text.PlainText
            color: Theme.muted
            font.pixelSize: 13
            wrapMode: Text.Wrap
        }
    }

    component Bar: Rectangle {
        id: bar
        property string message
        property color messageColor: Theme.text
        property string action
        signal activated()

        Layout.fillWidth: true
        implicitHeight: 52
        radius: Theme.radius
        color: Theme.surface
        border.color: Theme.border

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 16
            anchors.rightMargin: 10
            spacing: 12

            Text {
                Layout.fillWidth: true
                text: bar.message
                textFormat: Text.PlainText
                color: bar.messageColor
                font.pixelSize: 13
                elide: Text.ElideRight
            }
            AbstractButton {
                id: button
                visible: bar.action !== ""
                implicitWidth: label.implicitWidth + 28
                implicitHeight: 32
                text: bar.action
                onClicked: bar.activated()
                background: Rectangle {
                    radius: 8
                    color: Theme.accent
                    border.width: button.visualFocus ? 2 : 0
                    border.color: Theme.text
                    opacity: button.hovered ? 0.9 : 1
                }
                contentItem: Text {
                    id: label
                    text: button.text
                    color: Theme.accentText
                    font.pixelSize: 13
                    font.weight: Font.Medium
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }

    component NavButton: AbstractButton {
        id: nav

        property string label
        required property string iconName
        property bool current: false

        Layout.fillWidth: true
        implicitHeight: 36
        text: label
        Accessible.name: label
        ToolTip.text: label
        ToolTip.visible: settings.narrow && hovered
        ToolTip.delay: 400

        background: Rectangle {
            radius: 8
            color: nav.current ? Theme.surface : nav.hovered || nav.visualFocus ? Theme.hover : "transparent"
        }
        contentItem: Item {
            Icon {
                x: settings.narrow ? (parent.width - width) / 2 : 10
                anchors.verticalCenter: parent.verticalCenter
                name: nav.iconName
                size: 16
                color: nav.current || nav.hovered ? Theme.text : Theme.muted
            }
            Text {
                visible: !settings.narrow
                anchors.left: parent.left
                anchors.leftMargin: 36
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: nav.label
                textFormat: Text.PlainText
                color: nav.current || nav.hovered ? Theme.text : Theme.muted
                font.pixelSize: 14
                elide: Text.ElideRight
            }
        }
    }
}
