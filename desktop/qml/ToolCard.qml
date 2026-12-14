import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Something done for a request: a command of Stewart, or a shell command the agent ran.
Item {
    id: card

    required property string name
    required property string title
    required property string input
    required property string output
    required property string state_
    property bool expanded: false

    readonly property bool shell: name === "run_command"
    readonly property string label: {
        if (shell)
            return ({running: "Running", stopped: "Stopped"})[state_] ?? "Ran"
        const words = name.replace(/_/g, " ")
        return words.charAt(0).toUpperCase() + words.slice(1)
    }

    implicitHeight: layout.implicitHeight - 8

    ColumnLayout {
        id: layout
        y: -4 // the line is as high as its text, its background reaches out
        width: parent.width
        spacing: 4

        AbstractButton {
            id: header
            Layout.leftMargin: -10
            Layout.maximumWidth: card.width + 20
            implicitHeight: 32
            Accessible.name: card.label + " " + card.title
            onClicked: card.expanded = !card.expanded

            background: ButtonSurface { button: header }
            contentItem: RowLayout {
                spacing: 9

                Item {
                    Layout.leftMargin: 10
                    implicitWidth: 14
                    implicitHeight: 14

                    Icon {
                        visible: card.state_ !== "running"
                        size: 14
                        name: card.state_ === "done" ? "check" : card.state_ === "error" ? "x" : "square"
                        color: card.state_ === "done" ? Theme.success : card.state_ === "error" ? Theme.error : Theme.faint
                    }
                    Rectangle {
                        visible: card.state_ === "running"
                        anchors.centerIn: parent
                        width: 8
                        height: 8
                        radius: 4
                        color: Theme.accent
                        SequentialAnimation on opacity {
                            running: card.state_ === "running"
                            loops: Animation.Infinite
                            NumberAnimation { to: 0.25; duration: 600; easing.type: Easing.InOutQuad }
                            NumberAnimation { to: 1; duration: 600; easing.type: Easing.InOutQuad }
                        }
                    }
                }
                Text {
                    text: card.label
                    color: Theme.text
                    font.pixelSize: 13
                    font.weight: Font.Medium
                }
                Text {
                    Layout.fillWidth: true
                    text: card.title.replace(/\s+/g, " ")
                    textFormat: Text.PlainText
                    color: Theme.muted
                    elide: Text.ElideRight
                    font.pixelSize: card.shell ? 12 : 13
                    font.family: card.shell ? Theme.mono : Qt.application.font.family
                }
                Icon {
                    Layout.rightMargin: 10
                    size: 14
                    name: card.expanded ? "chevron-down" : "chevron-right"
                    color: Theme.faint
                }
            }
        }

        Loader {
            Layout.fillWidth: true
            Layout.bottomMargin: 8
            active: card.expanded
            visible: active
            sourceComponent: ColumnLayout {
                spacing: 8
                CodeBlock {
                    Layout.fillWidth: true
                    code: card.input
                    language: card.shell ? "bash" : "python"
                    label: "Command"
                    maximumHeight: 240
                }
                CodeBlock {
                    Layout.fillWidth: true
                    visible: card.output.trim() !== ""
                    code: card.output.replace(/\n+$/, "")
                    label: card.state_ === "error" ? "Error" : "Output"
                    maximumHeight: 320
                }
            }
        }
    }
}
