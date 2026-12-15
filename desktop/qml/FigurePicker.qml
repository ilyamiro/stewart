pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import "visi.mjs" as Engine

// Stewart's faces to choose from, as they are: one that is pointed at moves.
Grid {
    id: picker

    property var options: []
    property string value
    signal chosen(string value)

    readonly property real cell: (width + spacing) / columns - spacing

    columns: width < 480 ? 4 : 7
    spacing: 8

    Repeater {
        model: picker.options

        delegate: AbstractButton {
            id: option

            required property var modelData
            readonly property bool current: modelData.value === picker.value

            width: picker.cell
            height: 138
            bottomPadding: 10
            text: modelData.title
            Accessible.checkable: true
            Accessible.checked: current
            onClicked: picker.chosen(modelData.value)

            background: ButtonSurface {
                button: option
                color: option.current ? Theme.selected : Theme.raised
            }
            contentItem: Item {
                VisiCanvas {
                    id: canvas

                    property var engine: null
                    property int drawn: 0

                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: label.top
                    anchors.bottomMargin: 2
                    width: option.width
                    height: 104
                    rate: option.hovered ? 60 : 12
                    onFrame: now => { // only while it can be seen, so nothing is done before the settings are opened
                        if (!engine)
                            engine = Engine.create({ figure: option.modelData.value }, (width, height, bytes) => canvas.setOutline(width, height, bytes))
                        if (drawn > 1 && !option.hovered)
                            return
                        engine.resize(width, height, Screen.devicePixelRatio)
                        engine.frame(now)
                        draw(engine.uniforms)
                        drawn++
                    }
                }
                Text {
                    id: label
                    anchors.bottom: parent.bottom
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: option.text
                    textFormat: Text.PlainText
                    color: option.current ? Theme.accent : option.hovered ? Theme.text : Theme.muted
                    font.pixelSize: 12
                }
            }
        }
    }
}
