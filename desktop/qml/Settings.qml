pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// What is in the settings window: pages of settings, the plugins and the voice commands.
Rectangle {
    id: settings

    signal closed()

    readonly property var pages: Client.settings.pages ?? []
    readonly property bool narrow: width < 720
    readonly property int margin: narrow ? 16 : 32
    readonly property int navWidth: narrow ? 56 : 220
    readonly property real columnWidth: Math.max(0, Math.min(720, width - navWidth - 2 * margin))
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

    readonly property var icons: ({ general: "sliders", wake: "moon", microphone: "mic", recognition: "waveform",
        requests: "message", voice: "volume", appearance: "eye", startup: "power" })

    function open(id) {
        page = id
        flick.contentY = 0
        if (Client.settingsError !== "")
            Client.loadSettings() // without the error
    }

    function opened() {
        forceActiveFocus()
        Client.loadSettings() // the files may have been edited since
    }

    radius: Theme.windowRadius
    color: Theme.background
    focus: true
    Component.onCompleted: if (!loaded) Client.loadSettings()

    Timer {
        interval: 60000
        running: settings.restarting
        onTriggered: settings.restarting = false // it did not come back
    }
    Shortcut {
        sequences: ["Ctrl+,"]
        enabled: settings.visible
        onActivated: settings.closed()
    }

    Connections {
        target: Client
        function onConnectedChanged() {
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

    Item {
        anchors.fill: parent

        Rectangle {
            id: navPane
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            width: settings.navWidth
            topLeftRadius: settings.radius
            bottomLeftRadius: settings.radius
            color: Theme.sidebar
            clip: true

            Flickable {
                id: navFlick
                anchors.fill: parent
                contentWidth: width
                contentHeight: navColumn.height + 10
                boundsBehavior: Flickable.StopAtBounds
                clip: true

                Column {
                    id: navColumn
                    x: 10
                    width: navFlick.width - 20
                    spacing: 2

                    Text {
                        width: navColumn.width
                        height: 58
                        leftPadding: 10
                        verticalAlignment: Text.AlignVCenter
                        text: settings.narrow ? "" : "Settings"
                        color: Theme.text
                        font.pixelSize: 15
                        font.weight: Font.DemiBold
                    }

                    Repeater {
                        model: settings.pages

                        delegate: NavButton {
                            required property var modelData
                            width: navColumn.width
                            label: modelData.title
                            iconName: settings.icons[modelData.id] ?? "sliders"
                            current: settings.current === modelData.id
                            onClicked: settings.open(modelData.id)
                        }
                    }
                    NavButton {
                        width: navColumn.width
                        label: "Plugins"
                        iconName: "blocks"
                        current: settings.current === "plugins"
                        onClicked: settings.open("plugins")
                    }
                    NavButton {
                        width: navColumn.width
                        label: "Commands"
                        iconName: "terminal"
                        current: settings.onCommands
                        onClicked: {
                            settings.commandsPlugin = ""
                            settings.open("commands")
                        }
                    }
                }
            }
        }

        Item {
            anchors.left: navPane.right
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom

            Item {
                id: headerBar
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: Math.max(pageTitle.height + 6, closeButton.height) + 16

                PageTitle {
                    id: pageTitle
                    anchors.left: parent.left
                    anchors.leftMargin: pageColumn.x
                    anchors.right: closeButton.left
                    anchors.rightMargin: 12
                    y: 20
                }
                IconButton {
                    id: closeButton
                    anchors.right: parent.right
                    anchors.rightMargin: 14
                    y: 14
                    iconName: "x"
                    text: "Close (Esc)"
                    onClicked: settings.closed()
                }
            }

            Item {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: headerBar.bottom
                anchors.bottom: footerBar.top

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
                    contentHeight: pageColumn.height + 20 + settings.margin
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    ScrollBar.vertical: Scroll { bottomPadding: settings.radius }

                    Column {
                        id: pageColumn
                        x: Math.max(0, (flick.width - width) / 2)
                        y: 20
                        width: settings.columnWidth
                        spacing: 28

                        Repeater {
                            model: settings.current === "plugins" || !settings.currentPage ? [] : settings.currentPage.groups
                            delegate: SettingGroup {
                                required property var modelData
                                width: pageColumn.width
                                title: modelData.title ?? ""
                                fields: modelData.fields
                            }
                        }
                        Column {
                            id: pluginsColumn
                            visible: settings.current === "plugins"
                            width: pageColumn.width
                            spacing: 12
                            Repeater {
                                model: settings.current === "plugins" ? Client.settings.plugins ?? [] : []
                                delegate: PluginCard {
                                    required property var modelData
                                    plugin: modelData
                                    width: pluginsColumn.width
                                    onCommandsRequested: id => {
                                        settings.commandsPlugin = id
                                        settings.open("commands")
                                    }
                                }
                            }
                        }
                    }
                }

                Loader {
                    active: settings.loaded && settings.onCommands
                    visible: active
                    x: Math.max(0, (parent.width - width) / 2)
                    y: 20
                    width: settings.columnWidth
                    height: parent.height - 20
                    sourceComponent: CommandList {
                        plugin: settings.commandsPlugin
                    }
                }
                Fade { visible: !settings.onCommands }
            }

            Item {
                id: footerBar
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: bars.visibleChildren.length > 0 ? bars.height + 28 : 0

                Fade {
                    y: -height
                    visible: parent.height > 0
                    rotation: 180
                }
                Column {
                    id: bars
                    y: 12
                    x: Math.max(0, (parent.width - width) / 2)
                    width: settings.columnWidth
                    spacing: 8

                    Bar {
                        width: bars.width
                        visible: Client.settingsError !== ""
                        message: Client.settingsError
                        messageColor: Theme.error
                    }
                    Bar {
                        width: bars.width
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

    component PageTitle: Column {
        spacing: 4

        Text {
            width: parent.width
            text: settings.pageTitle
            textFormat: Text.PlainText
            color: Theme.text
            font.pixelSize: 22
            font.weight: Font.DemiBold
        }
        Text {
            width: parent.width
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

        implicitHeight: 52
        height: 52
        radius: Theme.radius
        color: Theme.raised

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
            FilledButton {
                visible: bar.action !== ""
                text: bar.action
                onClicked: bar.activated()
            }
        }
    }

    component NavButton: AbstractButton {
        id: nav

        property string label
        required property string iconName
        property bool current: false

        implicitHeight: 38
        height: 38
        text: label
        Accessible.name: label

        Tip {
            visible: settings.narrow && nav.hovered
            text: nav.label
        }

        background: ButtonSurface {
            button: nav
            color: nav.current ? Theme.selected : "transparent"
        }
        contentItem: Item {
            Icon {
                x: settings.narrow ? (parent.width - width) / 2 : 10
                anchors.verticalCenter: parent.verticalCenter
                name: nav.iconName
                size: 16
                color: nav.current ? Theme.accent : nav.hovered ? Theme.text : Theme.muted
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
