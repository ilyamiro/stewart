pragma ComponentBehavior: Bound
import QtQuick

// Bars that jump with the user's voice, the lowest tones in the middle; a quiet row of dots until there is one.
Row {
    id: voice

    readonly property bool speaking: Client.voice.length > 0

    spacing: 3
    Accessible.role: Accessible.Indicator
    Accessible.name: speaking ? "Hearing you" : "Microphone"

    Repeater {
        model: 9
        Item {
            id: bar
            required property int index
            width: 3
            height: 28

            Rectangle {
                anchors.centerIn: parent
                width: parent.width
                height: 3 + 25 * (Client.voice[Math.abs(bar.index - 4)] ?? 0)
                radius: 1.5
                color: voice.speaking ? Theme.accent : Theme.track
                // As long as it takes until the next loudness comes, so that the bars never rest while speaking.
                Behavior on height { NumberAnimation { duration: voice.speaking ? 80 : 260; easing.type: Easing.OutQuad } }
                Behavior on color { ColorAnimation { duration: 200 } }
            }
        }
    }
}
