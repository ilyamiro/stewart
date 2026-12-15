import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A plugin with its on/off switch and, folded away, its own settings.
Rectangle {
    id: card

    property var plugin

    readonly property var fields: plugin.fields ?? []
    readonly property int commands: (Client.settings.commands ?? []).filter(c => c.plugin === plugin.id).length
    property bool expanded: false

    signal commandsRequested(string plugin)

    implicitHeight: content.implicitHeight
    radius: Theme.radius
    color: Theme.surface

    ColumnLayout {
        id: content
        width: parent.width
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Layout.topMargin: 14
            Layout.bottomMargin: 14
            spacing: 12

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3

                Text {
                    Layout.fillWidth: true
                    text: card.plugin.title
                    textFormat: Text.PlainText
                    color: Theme.text
                    font.pixelSize: 14
                    font.weight: Font.Medium
                    wrapMode: Text.Wrap

                    TapHandler {
                        enabled: card.fields.length > 0
                        onTapped: card.expanded = !card.expanded
                    }
                }
                Text {
                    Layout.fillWidth: true
                    visible: text !== ""
                    text: card.plugin.description ?? ""
                    textFormat: Text.PlainText
                    color: Theme.muted
                    font.pixelSize: 12
                    lineHeight: 1.2
                    wrapMode: Text.Wrap

                    TapHandler {
                        enabled: card.fields.length > 0
                        onTapped: card.expanded = !card.expanded
                    }
                }
                AbstractButton {
                    id: link
                    visible: card.commands > 0
                    text: card.commands + (card.commands === 1 ? " command" : " commands")
                    implicitWidth: label.implicitWidth
                    implicitHeight: 20
                    onClicked: card.commandsRequested(card.plugin.id)
                    background: null
                    contentItem: Text {
                        id: label
                        text: link.text
                        color: link.hovered || link.visualFocus ? Theme.muted : Theme.faint
                        font.pixelSize: 12
                        font.underline: link.hovered || link.visualFocus
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }

            IconButton {
                visible: card.fields.length > 0
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: -4
                iconName: card.expanded ? "chevron-down" : "chevron-right"
                text: card.expanded ? "Hide settings" : "Show settings"
                onClicked: card.expanded = !card.expanded
            }

            Toggle {
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: 0
                on: Client.values[card.plugin.enabled] === true
                Accessible.name: "Enable " + card.plugin.title
                onClicked: Client.setValue(card.plugin.enabled, !on)
            }
        }

        Loader {
            Layout.fillWidth: true
            Layout.bottomMargin: 4
            active: card.expanded && card.fields.length > 0
            visible: active
            opacity: Client.values[card.plugin.enabled] === true ? 1 : 0.5
            sourceComponent: SettingRows {
                fields: card.fields
            }
        }
    }
}
