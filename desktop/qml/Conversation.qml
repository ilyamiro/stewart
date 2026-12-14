pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import Qt.labs.qmlmodels

Flickable {
    id: view

    // New messages keep the end in view, unless the user has scrolled up.
    property bool following: true

    function follow() {
        if (following)
            contentY = Math.max(0, contentHeight - height)
    }

    contentWidth: width
    contentHeight: column.height + 48
    boundsBehavior: Flickable.StopAtBounds
    acceptedButtons: Qt.NoButton // dragging selects text
    clip: true
    onContentHeightChanged: follow()
    onHeightChanged: follow()
    onContentYChanged: {
        if (moving || scrollBar.pressed)
            following = contentY >= contentHeight - height - 4
    }

    ScrollBar.vertical: ScrollBar {
        id: scrollBar
        visible: size < 1
        contentItem: Rectangle {
            implicitWidth: 6
            radius: 3
            color: scrollBar.active ? Theme.border : Theme.hover
        }
    }

    Connections {
        target: Client
        function onChatChanged() {
            view.following = true
            view.follow()
        }
    }

    component Bubble: Item {
        id: bubble
        property alias text: edit.text
        property alias color: edit.color
        width: column.width
        implicitHeight: box.height

        Rectangle {
            id: box
            anchors.right: parent.right
            width: edit.width + 32
            height: edit.height + 20
            radius: 16
            color: Theme.surface

            TextEdit {
                id: edit
                x: 16
                y: 10
                width: Math.min(Math.ceil(measure.width), bubble.width * 0.8 - 32)
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                readOnly: true
                selectByMouse: true
                color: Theme.text
                selectionColor: Theme.accent
                selectedTextColor: Theme.accentText
                font.pixelSize: 15
            }
            Text { // as wide as the text would be without wrapping
                id: measure
                visible: false
                text: edit.text
                textFormat: Text.PlainText
                font: edit.font
            }
        }
    }

    Column {
        id: column
        y: 24
        width: Math.min(view.width - 48, Theme.column)
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 16

        Repeater {
            model: Client.messages
            delegate: DelegateChooser {
                role: "type"

                DelegateChoice {
                    roleValue: "user"
                    Bubble {
                        required property var model
                        text: model.text
                    }
                }
                DelegateChoice {
                    roleValue: "assistant"
                    Blocks { width: column.width }
                }
                DelegateChoice {
                    roleValue: "tool"
                    ToolCard {
                        required property var model
                        width: column.width
                        state_: model.state
                    }
                }
                DelegateChoice {
                    roleValue: "unmatched"
                    Text {
                        width: column.width
                        text: Client.status.agent || !Client.connected ? "No command matches this." : "No command matches this. Turn on the Antigravity plugin to ask for anything."
                        color: Theme.faint
                        wrapMode: Text.Wrap
                        font.pixelSize: 13
                    }
                }
            }
        }

        Blocks {
            width: column.width
            visible: blocks.length > 0
            blocks: Client.stream
        }

        Row { // the agent is thinking
            visible: Client.status.thinking === true && Client.stream.length === 0
            spacing: 5
            Repeater {
                model: 3
                Rectangle {
                    id: dot
                    required property int index
                    width: 7
                    height: 7
                    radius: 3.5
                    color: Theme.accent
                    opacity: 0.25
                    SequentialAnimation on opacity {
                        running: dot.visible
                        loops: Animation.Infinite
                        PauseAnimation { duration: dot.index * 160 }
                        NumberAnimation { to: 1; duration: 320 }
                        NumberAnimation { to: 0.25; duration: 320 }
                        PauseAnimation { duration: (2 - dot.index) * 160 + 200 }
                    }
                }
            }
        }

        Bubble { // what the microphone hears right now
            visible: text !== ""
            text: Client.partial
            color: Theme.muted
        }
    }
}
