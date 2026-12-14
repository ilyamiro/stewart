pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import org.kde.syntaxhighlighting

// Code or command output, in a card that scrolls sideways.
Rectangle {
    id: block

    required property string code
    property string language
    property string label: language
    property int maximumHeight: 0 // 0: as high as the code

    function definition() {
        const found = Repository.definitionForName(language)
        return found.name !== "" && found.name !== "None" ? found : Repository.definitionForFileName("x." + language)
    }

    implicitHeight: layout.implicitHeight
    color: Theme.sidebar
    radius: Theme.radius
    border.color: Theme.border

    ColumnLayout {
        id: layout
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 14
            Layout.rightMargin: 6
            Layout.topMargin: 4

            Text {
                Layout.fillWidth: true
                text: block.label
                textFormat: Text.PlainText
                color: Theme.faint
                font.pixelSize: 12
                elide: Text.ElideRight
            }
            IconButton {
                id: copyButton
                property bool copied: false
                iconName: copied ? "check" : "copy"
                iconSize: 14
                text: "Copy"
                onClicked: {
                    Client.copy(block.code)
                    copied = true
                    reset.restart()
                }
                Timer {
                    id: reset
                    interval: 1500
                    onTriggered: copyButton.copied = false
                }
            }
        }

        Flickable {
            Layout.fillWidth: true
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            Layout.bottomMargin: 12
            implicitHeight: block.maximumHeight ? Math.min(edit.implicitHeight, block.maximumHeight) : edit.implicitHeight
            contentWidth: edit.implicitWidth
            contentHeight: edit.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            acceptedButtons: Qt.NoButton // dragging selects text
            clip: true

            TextEdit {
                id: edit
                text: block.code
                textFormat: TextEdit.PlainText
                readOnly: true
                selectByMouse: true
                color: Theme.text
                selectionColor: Theme.accent
                selectedTextColor: Theme.accentText
                font.family: Theme.mono
                font.pixelSize: 13
            }
        }
    }

    Loader {
        active: block.language !== ""
        sourceComponent: SyntaxHighlighter {
            textEdit: edit
            definition: block.definition()
            theme: Repository.theme("GitHub Dark")
        }
    }
}
