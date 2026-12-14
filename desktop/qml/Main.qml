import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window

    readonly property bool narrow: width < 720
    property bool sidebarOpen: true
    property bool settingsOpen: false

    width: 1120
    height: 780
    minimumWidth: 420
    minimumHeight: 360
    visible: true
    title: "Stewart"
    color: Theme.background
    palette.toolTipBase: Theme.surface
    palette.toolTipText: Theme.text
    onNarrowChanged: sidebarOpen = !narrow
    Component.onCompleted: composer.focusInput()

    Shortcut {
        sequences: ["Ctrl+N"]
        onActivated: {
            window.settingsOpen = false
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
        onActivated: window.settingsOpen = !window.settingsOpen
    }

    Loader {
        anchors.fill: parent
        active: window.settingsOpen
        sourceComponent: Settings {
            onClosed: {
                window.settingsOpen = false
                composer.focusInput()
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        visible: !window.settingsOpen
        spacing: 0

        Sidebar {
            Layout.fillHeight: true
            Layout.preferredWidth: window.sidebarOpen ? 260 : 0
            visible: Layout.preferredWidth > 0
            onCollapse: window.sidebarOpen = false
            onSettings: window.settingsOpen = true
            onChosen: {
                if (window.narrow)
                    window.sidebarOpen = false
                composer.focusInput()
            }
            Behavior on Layout.preferredWidth {
                NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: window.sidebarOpen ? 24 : 10
                Layout.rightMargin: 24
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
                Layout.fillWidth: true
                Layout.fillHeight: true

                Conversation { anchors.fill: parent }

                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 48, 440)
                    visible: Client.messages.count === 0 && Client.partial === ""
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

            Rectangle { // shown while there is no Stewart to talk to
                id: offline
                property string note: "Stewart is not running."

                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: composer.width
                Layout.bottomMargin: 10
                visible: !Client.connected
                implicitHeight: 46
                radius: Theme.radius
                color: "transparent"
                border.color: Theme.border
                onVisibleChanged: note = "Stewart is not running."

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 16
                    anchors.rightMargin: 8
                    Text {
                        Layout.fillWidth: true
                        text: offline.note
                        color: Theme.muted
                        elide: Text.ElideRight
                        font.pixelSize: 13
                    }
                    AbstractButton {
                        id: start
                        text: "Start"
                        implicitWidth: 64
                        implicitHeight: 30
                        onClicked: offline.note = Client.startStewart() ? "Starting Stewart…" : "The stewart command was not found."
                        background: Rectangle {
                            radius: 8
                            color: Theme.accent
                            opacity: start.hovered ? 0.88 : 1
                        }
                        contentItem: Text {
                            text: start.text
                            color: Theme.accentText
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            font.pixelSize: 13
                            font.weight: Font.Medium
                        }
                    }
                }
            }

            Composer {
                id: composer
                Layout.alignment: Qt.AlignHCenter
                Layout.fillWidth: true
                Layout.maximumWidth: Theme.column + 24
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                Layout.bottomMargin: 18
            }
        }
    }
}
