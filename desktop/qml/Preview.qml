import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts

// A video, film or picture that was opened: a click opens it again.
AbstractButton {
    id: card

    required property var about // `preview` of api/shown.py
    readonly property bool film: about.poster === true

    implicitHeight: 112
    implicitWidth: 460
    Accessible.name: card.about.title
    onClicked: Qt.openUrlExternally(card.about.url)

    HoverHandler { cursorShape: Qt.PointingHandCursor }

    background: Rectangle {
        color: card.down ? Theme.raised : card.hovered || card.visualFocus ? Qt.lighter(Theme.surface, 1.15) : Theme.surface
        radius: Theme.radius
        Behavior on color { ColorAnimation { duration: 160 } }
    }

    contentItem: RowLayout {
        spacing: 16

        Item {
            id: frame
            Layout.margins: 8
            Layout.rightMargin: 0
            Layout.fillHeight: true
            Layout.preferredWidth: height * (card.film ? 2 / 3 : 16 / 9)

            Rectangle { // until it is loaded, or without a connection
                anchors.fill: parent
                radius: Theme.controlRadius
                color: Theme.raised
                Icon {
                    anchors.centerIn: parent
                    name: "play"
                    size: 22
                    color: Theme.faint
                }
            }
            Image {
                id: image
                anchors.fill: parent
                source: card.about.image ?? ""
                sourceSize.height: 360
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                opacity: status === Image.Ready ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
                layer.enabled: true
                layer.effect: MultiEffect {
                    maskEnabled: true
                    maskSource: mask
                    maskThresholdMin: 0.5
                    maskSpreadAtMin: 1
                }
            }
            Rectangle {
                id: mask
                anchors.fill: parent
                radius: Theme.controlRadius
                visible: false
                layer.enabled: true
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.rightMargin: 16
            spacing: 5

            Text {
                Layout.fillWidth: true
                text: card.about.title
                textFormat: Text.PlainText
                color: Theme.text
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                font.pixelSize: 14
                font.weight: Font.DemiBold
            }
            Text {
                Layout.fillWidth: true
                visible: text !== ""
                text: card.about.subtitle ?? ""
                textFormat: Text.PlainText
                color: Theme.muted
                elide: Text.ElideRight
                font.pixelSize: 13
            }
        }
    }
}
