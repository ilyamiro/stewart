pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: sidebar

    signal collapse()
    signal chosen() // a conversation was opened or begun
    signal settings()

    property bool recentOpen: false // the chats not pinned are rarely gone back to, so they start folded away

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
            implicitHeight: 38
            text: "New chat"
            onClicked: {
                Client.newChat()
                sidebar.chosen()
            }
            background: ButtonSurface {
                button: newChat
                color: Theme.surface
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
            visible: Client.chats[0]?.pinned === true
            text: "Pinned"
            color: Theme.faint
            font.pixelSize: 12
        }

        ListView {
            id: chats
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 10
            Layout.rightMargin: 10
            Layout.topMargin: Client.chats[0]?.pinned ? 0 : 12
            // The pinned chats, then the header that folds the others away, then those if it is open.
            model: {
                const pinned = Client.chats.filter(chat => chat.pinned)
                const recent = Client.chats.filter(chat => !chat.pinned)
                if (recent.length === 0)
                    return pinned
                return [...pinned, {header: true, id: "", title: "", pinned: false, count: recent.length},
                        ...(sidebar.recentOpen ? recent : [])]
            }
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: Scroll {}

            delegate: Column {
                id: row
                required property var modelData
                required property int index

                width: ListView.view.width
                spacing: 2

                Item { // the header of the chats not pinned
                    visible: row.modelData.header === true
                    width: row.width
                    height: recent.height + (row.index > 0 ? 12 : 0)

                    AbstractButton {
                        id: recent
                        y: parent.height - height
                        width: parent.width
                        implicitHeight: 28
                        text: "Recent"
                        onClicked: sidebar.recentOpen = !sidebar.recentOpen

                        background: ButtonSurface { button: recent }
                        contentItem: Row {
                            leftPadding: 9
                            spacing: 6
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: recent.text + " · " + row.modelData.count
                                color: recent.hovered ? Theme.muted : Theme.faint
                                font.pixelSize: 12
                            }
                            Icon {
                                anchors.verticalCenter: parent.verticalCenter
                                name: sidebar.recentOpen ? "chevron-down" : "chevron-right"
                                size: 12
                                color: recent.hovered ? Theme.muted : Theme.faint
                            }
                        }
                    }
                }

                AbstractButton {
                    id: entry
                    visible: row.modelData.header !== true
                    readonly property var modelData: row.modelData
                    property bool confirming: false
                    readonly property bool current: modelData.id === Client.chat

                    width: row.width
                    implicitHeight: 34
                    text: modelData.title
                    onClicked: {
                        Client.openChat(modelData.id)
                        sidebar.chosen()
                    }
                    onHoveredChanged: if (!hovered) confirming = false

                    background: ButtonSurface {
                        button: entry
                        color: entry.current ? Theme.selected : "transparent"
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
                        Rectangle { // the agent still works on a request made in it
                            visible: !entry.current && !entry.hovered && Client.status.thinking === true
                                     && Client.status.working === entry.modelData.id
                            width: 6
                            height: 6
                            radius: 3
                            color: Theme.accent
                            Layout.rightMargin: 10
                        }
                        IconButton {
                            visible: (entry.hovered && !entry.confirming) || (entry.modelData.pinned && !entry.hovered)
                            iconName: "pin"
                            iconSize: 14
                            iconColor: entry.modelData.pinned ? Theme.accent : hovered ? Theme.text : Theme.faint
                            text: entry.modelData.pinned ? "Unpin" : "Pin"
                            implicitWidth: 26
                            implicitHeight: 26
                            onClicked: Client.pinChat(entry.modelData.id, !entry.modelData.pinned)
                        }
                        IconButton {
                            visible: entry.hovered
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
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 10
            Layout.topMargin: 9
            Layout.bottomMargin: 9
            spacing: 9

            Rectangle {
                id: state
                width: 8
                height: 8
                radius: 4

                Rectangle { // grows with the user's voice
                    anchors.centerIn: parent
                    width: 8 + 10 * Math.max(0, ...Client.voice)
                    height: width
                    radius: width / 2
                    color: state.color
                    opacity: 0.3
                    Behavior on width { NumberAnimation { duration: 100; easing.type: Easing.OutQuad } }
                }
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
