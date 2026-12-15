import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: composer

    readonly property bool thinking: Client.status.thinking === true
    readonly property bool filled: input.text.trim() !== ""
    signal typed()

    function submit() {
        if (!filled || !Client.connected)
            return
        Client.send(input.text.trim())
        input.clear()
    }
    function focusInput() {
        input.forceActiveFocus()
    }

    implicitHeight: layout.implicitHeight + 20
    radius: 24
    color: Theme.surface

    ColumnLayout {
        id: layout
        anchors.fill: parent
        anchors.margins: 10
        spacing: 4

        ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(input.implicitHeight, 220)
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical: Scroll {
                parent: scroll
                x: scroll.width - width
                height: scroll.height
            }

            TextArea {
                id: input
                placeholderText: Client.status.agent ? "Ask anything, or give a command" : "Give a command"
                placeholderTextColor: Theme.faint
                color: Theme.text
                selectionColor: Theme.accent
                selectedTextColor: Theme.accentText
                wrapMode: TextArea.Wrap
                textFormat: TextEdit.PlainText
                font.pixelSize: 15
                leftPadding: 9
                rightPadding: 9
                topPadding: 7
                bottomPadding: 7
                background: null
                focus: true
                onTextChanged: if (text !== "") composer.typed()
                Keys.onPressed: event => {
                    if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier)) {
                        event.accepted = true
                        composer.submit()
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            ModelPicker { visible: models.length > 0 }
            Text {
                visible: Client.connected && !Client.status.agent
                Layout.leftMargin: 9
                text: "Commands only"
                color: Theme.faint
                font.pixelSize: 13
            }
            Item { Layout.fillWidth: true }

            Voice {
                Layout.rightMargin: 6
                visible: Client.connected && Client.status.mic !== "off" && Client.values["desktop.visualizer-wide"] !== true
                opacity: Client.status.mic === "listening" && !Client.status.speaking ? 1 : 0.5
            }
            AbstractButton {
                id: action
                // Stops the agent, unless the next request has been written already.
                readonly property bool stops: composer.thinking && !composer.filled
                implicitWidth: 34
                implicitHeight: 34
                enabled: Client.connected && (stops || composer.filled)
                text: stops ? "Stop" : "Send"
                Accessible.name: text
                onClicked: stops ? Client.stop() : composer.submit()

                background: ButtonSurface {
                    button: action
                    radius: height / 2
                    color: action.enabled ? Theme.accent : Theme.raised
                }
                contentItem: Item {
                    Icon {
                        anchors.centerIn: parent
                        visible: !action.stops
                        name: "arrow-up"
                        size: 18
                        color: action.enabled ? Theme.accentText : Theme.faint
                    }
                    Rectangle {
                        anchors.centerIn: parent
                        visible: action.stops
                        width: 11
                        height: 11
                        radius: 2
                        color: Theme.accentText
                    }
                }
            }
        }
    }
}
