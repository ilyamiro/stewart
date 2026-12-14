import QtQuick
import QtQuick.Controls

// The button that starts Stewart, shown while there is none to talk to: in the middle of an empty chat, or `docked` in
// the upper right corner beside a conversation. Its light lies on the whole chat, and once Stewart is there the button
// dissolves in it and it sinks to where one writes. Drawn by shaders/orb.frag and shaders/glow.frag.
Item {
    id: launcher

    property bool docked: false
    property bool starting: false
    property string problem: ""
    property real middle: height / 2 // of the chat, where it is when not docked
    signal clicked()

    readonly property real dockedWidth: dockedLabel.implicitWidth + 64 // of what it covers of the header
    readonly property real presence: 1 - phase(0, 0.5) // of the button
    readonly property real arrival: phase(0.4, 0.9) // of what takes its place

    property real dock: docked ? 1 : 0
    property real gone: Client.connected ? 1 : 0
    readonly property bool underway: starting || Client.connected // also while it disappears
    readonly property string label: underway ? "Starting Stewart…" : "Start Stewart"

    // How far `gone` is between two points, with a soft start and end
    function phase(from: real, to: real): real {
        const part = Math.max(0, Math.min(1, (gone - from) / (to - from)))
        return part * part * (3 - 2 * part)
    }

    visible: gone < 1
    enabled: !Client.connected

    Behavior on dock { NumberAnimation { duration: 620; easing.type: Easing.InOutCubic } }
    Behavior on gone { NumberAnimation { duration: Client.connected ? 1500 : 700 } }

    ShaderEffect {
        id: glow

        readonly property real breath: orb.power * (0.5 - 0.5 * Math.cos(orb.time * 2.1))

        readonly property vector2d size: Qt.vector2d(width, height)
        readonly property vector2d source: Qt.vector2d(button.x + button.width / 2,
                                                       button.y + button.height / 2 + button.sunk)
        readonly property real reach: Math.max(width * 0.55, height * 0.75) * (1 - 0.45 * launcher.dock)
                                      * (1 + 0.5 * button.sink + 0.06 * breath)
        property real strength: (0.2 + 0.04 * orb.hover + 0.04 * orb.flood + 0.03 * breath) * (1 - 0.6 * launcher.dock)
                                * (1 - launcher.phase(0.45, 1))
        property real swell: 0
        readonly property color accent: Theme.accent
        readonly property color warm: Theme.warm
        readonly property color cool: Theme.cool

        anchors.fill: parent
        fragmentShader: "shaders/glow.frag.qsb"

        NumberAnimation on swell {
            id: wave
            running: false
            from: 0
            to: 1
            duration: 1500
            easing.type: Easing.OutSine
        }
    }

    AbstractButton {
        id: button

        // Where the logo is that takes its place, or a little higher
        readonly property real rest: launcher.middle - 21 - 21 * launcher.presence
        readonly property real sink: launcher.phase(0.05, 1)
        readonly property real sunk: (launcher.height - y) * sink * (1 - launcher.dock) // how far its light has gone down
        property real diameter: 92 + (30 - 92) * launcher.dock
        // In an arc from one place to the other
        x: launcher.width / 2 + (launcher.width / 2 - 37) * launcher.dock - width / 2
        y: rest + (26 - rest) * launcher.dock * launcher.dock - height / 2
        width: diameter
        height: diameter
        scale: down ? 0.88 : 1
        text: launcher.label
        Accessible.name: text
        onPressed: orb.touch = Qt.vector2d(pressX / width * 2 - 1, 1 - pressY / height * 2)
        onClicked: {
            if (launcher.starting)
                return
            wave.restart()
            launcher.clicked()
        }
        Behavior on scale { SpringAnimation { spring: 5; damping: 0.28; epsilon: 0.001 } }

        HoverHandler { cursorShape: Qt.PointingHandCursor }

        background: Item {
            ShaderEffect {
                id: orb
                anchors.centerIn: parent
                anchors.verticalCenterOffset: button.sunk
                width: button.diameter * 3
                height: width

                readonly property real pixel: 6 / (width * Screen.devicePixelRatio)
                readonly property real melt: launcher.phase(0, 0.6)
                property vector2d touch
                readonly property color base: Theme.background
                readonly property color accent: Theme.accent
                property real time: 0
                property real hover: button.hovered || button.visualFocus ? 1 : 0
                property real flood: button.down || launcher.underway ? 1 : 0
                property real power: launcher.underway ? 1 : 0

                scale: 1 + 0.9 * melt
                fragmentShader: "shaders/orb.frag.qsb"

                Behavior on hover { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                Behavior on flood { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
                Behavior on power { NumberAnimation { duration: 800; easing.type: Easing.InOutCubic } }
                FrameAnimation {
                    running: launcher.visible && orb.power > 0
                    onTriggered: orb.time += Math.min(frameTime, 0.05)
                }
            }
        }
    }

    Column {
        anchors.horizontalCenter: parent.horizontalCenter
        y: launcher.middle + 46
        spacing: 7
        opacity: Math.max(0, 2 * launcher.presence - 1) * Math.max(0, 1 - 3 * launcher.dock)

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: launcher.label
            color: Theme.text
            font.pixelSize: 18
            font.weight: Font.DemiBold
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: launcher.problem !== "" ? launcher.problem : launcher.underway ? "" : "It is not running."
            color: launcher.problem !== "" ? Theme.error : Theme.muted
            font.pixelSize: 13
        }
    }

    Text {
        id: dockedLabel
        anchors.right: parent.right
        anchors.rightMargin: 64
        height: 52
        verticalAlignment: Text.AlignVCenter
        text: launcher.problem !== "" ? launcher.problem : launcher.label
        color: launcher.problem !== "" ? Theme.error : Theme.muted
        opacity: launcher.presence * Math.max(0, 3 * launcher.dock - 2)
        font.pixelSize: 13

        TapHandler {
            enabled: launcher.docked
            onTapped: button.click()
        }
    }
}
