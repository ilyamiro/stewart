import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

ApplicationWindow {
    id: window

    readonly property bool narrow: width < 720
    property bool sidebarOpen: true
    property alias settingsOpen: settings.visible
    property bool starting: false

    width: 1120
    height: 780
    minimumWidth: 420
    minimumHeight: 360
    visible: true
    title: "Stewart"
    color: Theme.background
    onNarrowChanged: sidebarOpen = !narrow
    Component.onCompleted: composer.focusInput()

    Connections {
        target: Client
        function onConnectedChanged() {
            window.starting = false
            launcher.problem = ""
        }
    }
    Timer {
        interval: 60000
        running: window.starting
        onTriggered: {
            window.starting = false
            launcher.problem = "Stewart did not start."
        }
    }

    Shortcut {
        sequences: ["Ctrl+N"]
        onActivated: {
            settings.close()
            Client.newChat()
        }
    }
    Shortcut {
        sequences: ["Ctrl+B"]
        onActivated: window.sidebarOpen = !window.sidebarOpen
    }
    Shortcut {
        sequences: ["Escape"]
        enabled: Client.status.thinking === true && !window.settingsOpen
        onActivated: Client.stop()
    }

    Shortcut {
        sequences: ["Ctrl+,"]
        enabled: !window.settingsOpen
        onActivated: settings.open()
    }

    Popup {
        id: settings

        readonly property int space: Math.max(12, Math.min(48, window.width * 0.04))

        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(parent.width - 2 * space, 980)
        height: Math.min(parent.height - 2 * space, 740)
        padding: 0
        modal: true
        focus: true
        closePolicy: Popup.CloseOnPressOutside // Settings takes Escape
        onOpened: page.item.opened()
        onClosed: composer.focusInput()

        Overlay.modal: Rectangle {
            color: "#a608070b"
            Behavior on opacity { NumberAnimation { duration: 180 } }
        }
        enter: Transition {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160; easing.type: Easing.OutCubic }
            NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: 240; easing.type: Easing.OutCubic }
        }
        exit: Transition {
            NumberAnimation { property: "opacity"; to: 0; duration: 120 }
            NumberAnimation { property: "scale"; to: 0.98; duration: 120 }
        }
        background: Item {
            RectangularShadow {
                anchors.fill: parent
                radius: Theme.windowRadius
                blur: 60
                offset.y: 18
                color: "#a0000000"
            }
        }
        contentItem: Loader { // built once, while nobody waits for it
            id: page
            asynchronous: !settings.visible
            sourceComponent: Settings { onClosed: settings.close() }
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Sidebar {
            Layout.fillHeight: true
            Layout.preferredWidth: window.sidebarOpen ? 260 : 0
            visible: Layout.preferredWidth > 0
            onCollapse: window.sidebarOpen = false
            onSettings: settings.open()
            onChosen: {
                if (window.narrow)
                    window.sidebarOpen = false
                composer.focusInput()
            }
            Behavior on Layout.preferredWidth {
                NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Voice {
                id: wideVoice
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: ground + Math.min(220, parent.height * 0.3)
                wide: true
                ground: composer.height + 18
                active: Client.values["desktop.visualizer-wide"] === true
            }

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: window.sidebarOpen ? 24 : 10
                    Layout.rightMargin: 24 + launcher.dockedWidth * launcher.presence * launcher.dock
                    Layout.preferredHeight: 52
                    spacing: 8

                    IconButton {
                        visible: !window.sidebarOpen
                        iconName: "panel"
                        text: "Show sidebar (Ctrl+B)"
                        onClicked: window.sidebarOpen = true
                    }
                    Text {
                        Layout.fillWidth: true
                        text: Client.chats.find(chat => chat.id === Client.chat)?.title ?? ""
                        textFormat: Text.PlainText
                        color: Theme.muted
                        elide: Text.ElideRight
                        font.pixelSize: 14
                    }
                }

                Item {
                    id: chat
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Conversation {
                        anchors.fill: parent
                        inset: visi.visible ? visi.room : 24
                    }
                    Fade { anchors.top: parent.top }
                    Fade {
                        anchors.bottom: parent.bottom
                        rotation: 180
                        opacity: 1 - wideVoice.speaking
                    }

                    ColumnLayout {
                        anchors.centerIn: parent
                        width: Math.min(parent.width - 48, 440)
                        visible: opacity > 0 && Client.messages.count === 0 && Client.partial === ""
                        opacity: launcher.arrival
                        spacing: 14

                        Image {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.preferredWidth: 56
                            Layout.preferredHeight: 56
                            source: "../stewart.png"
                            sourceSize: Qt.size(112, 112)
                        }
                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: "What can I do for you?"
                            color: Theme.text
                            wrapMode: Text.Wrap
                            font.pixelSize: 24
                            font.weight: Font.DemiBold
                        }
                    }
                }

                Composer {
                    id: composer
                    readonly property real inset: visi.visible ? visi.room - 6 : 18
                    Layout.fillWidth: true
                    Layout.maximumWidth: Theme.column + 24
                    Layout.leftMargin: Math.max(inset, (parent.width - Layout.maximumWidth) / 2)
                    Layout.rightMargin: 18
                    Layout.bottomMargin: 18
                    onTyped: visi.watch(composer)
                }
            }

            Visi {
                id: visi
                readonly property real room: breadth * height + 48 // what it takes of the chat's width
                // Smaller where it would take more than a third of the chat's width or much of its height
                height: Math.min(475, 0.6 * parent.height, (parent.width / 3 - 48) / breadth)
                x: (room - width) / 2
                anchors.bottom: parent.bottom
                anchors.bottomMargin: -0.06 * height // it fades out before its lower edge
                visible: parent.width >= 520
            }

            Launcher {
                id: launcher
                anchors.fill: parent
                docked: Client.messages.count > 0
                middle: 52 + chat.height / 2
                starting: window.starting || (page.item?.restarting ?? false)
                onClicked: {
                    window.starting = Client.startStewart()
                    problem = window.starting ? "" : "The stewart command was not found."
                }
            }
        }
    }
}
