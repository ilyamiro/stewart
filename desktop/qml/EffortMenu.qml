pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A slider over the thinking levels of a model, from the least to the most.
PopupMenu {
    id: menu

    property var levels: []
    property int currentIndex: -1
    signal picked(int index)

    function reset() {
        if (!slider.pressed)
            slider.value = Math.max(0, currentIndex)
    }

    width: 264
    padding: 16
    onAboutToShow: reset()
    onCurrentIndexChanged: reset()

    contentItem: ColumnLayout {
        spacing: 10

        RowLayout {
            Text {
                Layout.fillWidth: true
                text: "Effort"
                color: Theme.muted
                font.pixelSize: 13
            }
            Text {
                text: menu.levels[slider.value] ?? ""
                color: Theme.accent
                font.pixelSize: 13
                font.weight: Font.DemiBold
            }
        }

        Slider {
            id: slider

            // Where the centre of the handle is for a position from 0 to 1
            function at(position) {
                return handle.width / 2 + position * (width - handle.width)
            }

            Layout.fillWidth: true
            implicitHeight: 28
            padding: 0
            focus: true
            to: Math.max(1, menu.levels.length - 1)
            stepSize: 1
            snapMode: Slider.SnapAlways
            Accessible.name: "Effort"
            onPressedChanged: if (!pressed) menu.picked(value)

            background: Rectangle {
                y: 6
                width: slider.width
                height: 16
                radius: 8
                color: Theme.track

                Rectangle {
                    width: slider.handle.x + slider.handle.width / 2 + 8
                    height: parent.height
                    radius: 8
                    color: Theme.accent
                }
                Repeater {
                    model: menu.levels.length
                    Rectangle {
                        required property int index
                        x: slider.at(index / slider.to) - 2
                        y: 6
                        width: 4
                        height: 4
                        radius: 2
                        color: index <= slider.value ? Theme.accentText : Theme.muted
                        opacity: 0.6
                    }
                }
            }
            handle: Item {
                x: slider.visualPosition * (slider.width - width)
                y: 2
                width: 24
                height: 24
                Behavior on x { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }

                Rectangle {
                    anchors.centerIn: parent
                    width: 38
                    height: 38
                    radius: 19
                    color: Theme.accent
                    opacity: slider.pressed || slider.visualFocus ? 0.24 : slider.hovered ? 0.1 : 0
                    Behavior on opacity { NumberAnimation { duration: 120 } }
                }
                Rectangle {
                    anchors.fill: parent
                    radius: 12
                    color: Theme.text
                }
            }
        }

        RowLayout {
            Text {
                Layout.fillWidth: true
                text: "Faster"
                color: Theme.faint
                font.pixelSize: 12
            }
            Text {
                text: "Smarter"
                color: Theme.faint
                font.pixelSize: 12
            }
        }
    }
}
