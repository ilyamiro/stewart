import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: composer

    readonly property bool thinking: Client.status.thinking === true
    readonly property bool filled: input.text.trim() !== ""

    function submit() {
        if (!filled || !Client.connected)
            return
        Client.send(input.text.trim())
        input.clear()
    }
    function focusInput() {
        input.forceActiveFocus()
    }

    implicitHeight: layout.implicitHeight + 18
    radius: 18
    color: Theme.surface
    border.color: input.activeFocus ? Qt.alpha(Theme.accent, 0.55) : Theme.border

    ColumnLayout {
        id: layout
        anchors.fill: parent
        anchors.margins: 9
        spacing: 4

        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(input.implicitHeight, 220)
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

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

            ModelPicker { visible: current !== "" }
            Text {
                visible: Client.connected && !Client.status.agent
                Layout.leftMargin: 9
                text: "Commands only"
                color: Theme.faint
                font.pixelSize: 13
            }
            Item { Layout.fillWidth: true }

            AbstractButton {
                id: action
                // Stops the agent, unless the next request has been written already.
                readonly property bool stops: composer.thinking && !composer.filled
                implicitWidth: 32
                implicitHeight: 32
                enabled: Client.connected && (stops || composer.filled)
                text: stops ? "Stop" : "Send"
                Accessible.name: text
                onClicked: stops ? Client.stop() : composer.submit()

                background: Rectangle {
                    radius: 10
                    color: action.enabled ? Theme.accent : Theme.hover
                    opacity: action.hovered ? 0.88 : 1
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
