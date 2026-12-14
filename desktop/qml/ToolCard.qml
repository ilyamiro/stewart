pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Something done for a request, by a command of Stewart or one that the agent ran: a line for each of its parts
// ("Opened app: Telegram", see api/shown.py), and a preview of what was opened. A click shows the command itself.
Item {
    id: card

    required property string name
    required property string title
    required property string input
    required property string output
    required property string state_
    required property var parts
    property bool expanded: false

    readonly property bool shell: name === "run_command"
    readonly property bool more: input !== "" || output.trim() !== ""
    readonly property var lines: {
        if (parts.length > 0)
            return parts
        if (shell) // from before there were parts, as below
            return [{doing: "Running", done: "Ran", detail: title, code: true}]
        const words = name.replace(/_/g, " ")
        const label = words.charAt(0).toUpperCase() + words.slice(1)
        return [{doing: label, done: label, detail: title}]
    }

    implicitHeight: layout.implicitHeight

    ColumnLayout {
        id: layout
        width: parent.width
        spacing: 6

        Repeater {
            model: card.lines.length

            AbstractButton {
                id: line
                required property int index
                readonly property var part: card.lines[index] ?? ({})
                readonly property bool running: card.state_ === "running"
                readonly property string label: (card.state_ === "done" ? part.done : part.doing) ?? ""
                // The preview has it as its title.
                readonly property string detail: part.preview ? "" : (part.detail ?? "").replace(/\s+/g, " ")

                Layout.maximumWidth: card.width
                implicitHeight: 32
                enabled: card.more
                Accessible.name: label + (detail ? ": " + detail : "")
                onClicked: card.expanded = !card.expanded

                background: ButtonSurface {
                    button: line
                    anchors.fill: parent
                    anchors.leftMargin: -4
                    anchors.rightMargin: -6
                    anchors.topMargin: -3
                    anchors.bottomMargin: -3
                    radius: 13
                }
                contentItem: RowLayout {
                    spacing: 0

                    Rectangle {
                        Layout.preferredWidth: 32
                        Layout.preferredHeight: 32
                        Layout.rightMargin: 12
                        radius: 10
                        color: Theme.surface

                        Text {
                            anchors.centerIn: parent
                            visible: app.status !== Image.Ready
                            text: line.part.icon ?? "\u{f018d}" // a terminal
                            color: card.state_ === "error" ? Theme.error : card.state_ === "stopped" ? Theme.faint : Theme.accent
                            font.family: Theme.icons
                            font.pixelSize: 17
                        }
                        Image {
                            id: app
                            anchors.centerIn: parent
                            width: 22
                            height: 22
                            sourceSize: Qt.size(22 * Screen.devicePixelRatio, 22 * Screen.devicePixelRatio)
                            source: line.part.app ? "image://icon/" + encodeURIComponent(line.part.app) : ""
                        }
                        SequentialAnimation on opacity {
                            running: line.running
                            loops: Animation.Infinite
                            alwaysRunToEnd: true
                            NumberAnimation { to: 0.45; duration: 700; easing.type: Easing.InOutSine }
                            NumberAnimation { to: 1; duration: 700; easing.type: Easing.InOutSine }
                        }
                    }
                    Text {
                        text: line.label + (line.detail ? ":" : "")
                        textFormat: Text.PlainText
                        color: line.detail ? Theme.muted : Theme.text
                        font.pixelSize: 14
                    }
                    Text {
                        Layout.fillWidth: true
                        Layout.leftMargin: 6
                        visible: text !== ""
                        text: line.detail
                        textFormat: Text.PlainText
                        color: Theme.text
                        elide: Text.ElideRight
                        font.pixelSize: line.part.code ? 13 : 14
                        font.weight: line.part.code ? Font.Normal : Font.Medium
                        font.family: line.part.code ? Theme.mono : Qt.application.font.family
                    }
                    Text {
                        Layout.leftMargin: 10
                        visible: card.state_ === "error" || card.state_ === "stopped"
                        text: card.state_ === "error" ? "failed" : "stopped"
                        color: card.state_ === "error" ? Theme.error : Theme.faint
                        font.pixelSize: 13
                    }
                    Icon {
                        Layout.leftMargin: 8
                        Layout.rightMargin: 4
                        opacity: card.more && line.index === 0 && (line.hovered || line.visualFocus || card.expanded) ? 1 : 0
                        size: 14
                        name: "chevron-right"
                        color: Theme.faint
                        rotation: card.expanded ? 90 : 0
                        Behavior on opacity { NumberAnimation { duration: 120 } }
                        Behavior on rotation { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                    }
                }
            }
        }

        Repeater {
            model: card.lines.filter(part => part.preview)

            Preview {
                required property var modelData
                about: modelData.preview
                Layout.leftMargin: 44
                Layout.maximumWidth: card.width - 44
            }
        }

        Loader {
            Layout.fillWidth: true
            Layout.topMargin: 2
            active: card.expanded
            visible: active
            sourceComponent: ColumnLayout {
                spacing: 8
                CodeBlock {
                    Layout.fillWidth: true
                    visible: card.input !== ""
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
