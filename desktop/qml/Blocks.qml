pragma ComponentBehavior: Bound
import QtQuick

// A message of the assistant: prose and code blocks (see blocks.h).
Column {
    id: column

    required property var blocks

    spacing: 12

    Repeater {
        model: column.blocks.length // not the blocks, which would all be created anew while an answer grows

        Loader {
            id: loader
            required property int index
            readonly property var block: column.blocks[index] ?? ({code: false, text: ""})
            width: column.width
            sourceComponent: block.code ? code : prose

            Component {
                id: code
                CodeBlock {
                    code: loader.block.text
                    language: loader.block.language ?? ""
                }
            }
            Component {
                id: prose
                TextEdit {
                    id: edit
                    text: loader.block.text
                    textFormat: TextEdit.MarkdownText
                    wrapMode: TextEdit.Wrap
                    readOnly: true
                    selectByMouse: true
                    color: Theme.text
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.accentText
                    font.pixelSize: 15
                    onTextChanged: style.apply()
                    Component.onCompleted: style.apply()
                    ProseStyle {
                        id: style
                        document: edit.textDocument
                        linkColor: Theme.accent
                        borderColor: Theme.border
                        codeFont: Theme.mono
                        codeBackground: Theme.surface
                    }
                    onLinkActivated: link => {
                        if (/^https?:/.test(link))
                            Qt.openUrlExternally(link)
                    }
                    HoverHandler {
                        cursorShape: edit.hoveredLink ? Qt.PointingHandCursor : Qt.IBeamCursor
                    }
                }
            }
        }
    }
}
