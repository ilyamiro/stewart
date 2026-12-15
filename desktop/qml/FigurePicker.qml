pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import "visi.mjs" as Engine

// Stewart's faces to choose from, as they are: static previews are cached in a layer and only the hovered one animates.
Item {
    id: picker

    property var options: []
    property string value
    signal chosen(string value)

    readonly property int columns: width < 480 ? 4 : 7
    readonly property int spacing: 8
    readonly property real cell: Math.max(40, (width + spacing) / columns - spacing)

    implicitWidth: 0
    implicitHeight: grid.height

    Grid {
        id: grid
        width: picker.width
        columns: picker.columns
        spacing: picker.spacing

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
                        property real lastWidth: -1

                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.bottom: label.top
                        anchors.bottomMargin: 2
                        width: Math.max(1, option.width)
                        height: 104
                        active: visible && (option.hovered || drawn < 2)
                        rate: 60
                        layer.enabled: !option.hovered && drawn >= 2
                        onWidthChanged: {
                            if (Math.abs(width - lastWidth) > 1 && drawn >= 2)
                                drawn = 0
                        }
                        onFrame: now => {
                            if (width <= 1)
                                return
                            if (!engine)
                                engine = Engine.create({ figure: option.modelData.value }, (w, h, bytes) => canvas.setOutline(w, h, bytes))
                            const dpr = Screen.devicePixelRatio
                            if (width !== lastWidth) {
                                lastWidth = width
                                engine.resize(width, height, dpr)
                            }
                            engine.frame(now)
                            draw(engine.uniforms)
                            if (drawn < 2)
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
}
