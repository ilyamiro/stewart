pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: sidebar

    signal collapse()
    signal chosen() // a conversation was opened or begun
    signal settings()

    color: Theme.sidebar
    clip: true

    ColumnLayout {
        width: 260
        height: parent.height
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 10
            Layout.preferredHeight: 52
            spacing: 10

            Image {
                source: "../stewart.png"
                sourceSize: Qt.size(44, 44)
                Layout.preferredWidth: 22
                Layout.preferredHeight: 22
            }
            Text {
                Layout.fillWidth: true
                text: "Stewart"
                color: Theme.text
                font.pixelSize: 15
                font.weight: Font.DemiBold
            }
            IconButton {
                iconName: "panel"
                text: "Hide sidebar (Ctrl+B)"
                onClicked: sidebar.collapse()
            }
        }

        AbstractButton {
            id: newChat
            Layout.fillWidth: true
            Layout.leftMargin: 10
            Layout.rightMargin: 10
            implicitHeight: 36
            text: "New chat"
            onClicked: {
                Client.newChat()
                sidebar.chosen()
            }
            background: Rectangle {
                radius: 8
                color: newChat.hovered || newChat.visualFocus ? Theme.hover : "transparent"
            }
            contentItem: RowLayout {
                spacing: 10
                Icon {
                    Layout.leftMargin: 9
                    name: "plus"
                    color: Theme.accent
                }
                Text {
                    Layout.fillWidth: true
                    text: newChat.text
                    color: Theme.text
                    font.pixelSize: 14
                }
            }
        }

        Text {
            Layout.leftMargin: 19
            Layout.topMargin: 18
            Layout.bottomMargin: 6
            visible: chats.count > 0
            text: "Recent"
            color: Theme.faint
            font.pixelSize: 12
        }

        ListView {
            id: chats
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 10
            Layout.rightMargin: 10
            model: Client.chats
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            clip: true

            delegate: AbstractButton {
                id: entry
                required property var modelData
                property bool confirming: false
                readonly property bool current: modelData.id === Client.chat

                width: ListView.view.width
                implicitHeight: 34
                text: modelData.title
                onClicked: {
                    Client.openChat(modelData.id)
                    sidebar.chosen()
                }
                onHoveredChanged: if (!hovered) confirming = false

                background: Rectangle {
                    radius: 8
                    color: entry.current ? Theme.surface : entry.hovered || entry.visualFocus ? Theme.hover : "transparent"
                }
                contentItem: RowLayout {
                    spacing: 2
                    Text {
                        Layout.fillWidth: true
                        Layout.leftMargin: 9
                        Layout.rightMargin: 4
                        text: entry.confirming ? "Delete this chat?" : entry.text
                        textFormat: Text.PlainText
                        color: entry.current || entry.hovered ? Theme.text : Theme.muted
                        elide: Text.ElideRight
                        font.pixelSize: 13
                    }
                    IconButton {
                        visible: entry.hovered && Client.connected
                        iconName: entry.confirming ? "check" : "trash"
                        iconSize: 14
                        iconColor: entry.confirming ? Theme.error : hovered ? Theme.text : Theme.faint
                        text: entry.confirming ? "Delete for good" : "Delete"
                        implicitWidth: 26
                        implicitHeight: 26
                        Layout.rightMargin: 4
                        onClicked: {
                            if (entry.confirming)
                                Client.deleteChat(entry.modelData.id)
                            else
                                entry.confirming = true
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 10
            Layout.topMargin: 9
            Layout.bottomMargin: 9
            spacing: 9

            Rectangle {
                width: 8
                height: 8
                radius: 4
                color: !Client.connected ? Theme.error
                     : Client.status.speaking || Client.status.thinking ? Theme.accent
                     : Client.status.mic === "listening" ? Theme.success : Theme.faint
            }
            Text {
                Layout.fillWidth: true
                text: !Client.connected ? "Not running"
                    : Client.status.speaking ? "Speaking"
                    : Client.status.thinking ? "Working"
                    : Client.status.mic === "listening" ? "Listening"
                    : Client.status.mic === "asleep" ? "Asleep" : "Microphone off"
                color: Theme.muted
                font.pixelSize: 12
            }
            Text {
                text: Client.status.version ?? ""
                color: Theme.faint
                font.pixelSize: 12
            }
            IconButton {
                iconName: "settings"
                text: "Settings (Ctrl+,)"
                onClicked: sidebar.settings()
            }
        }
    }
}
