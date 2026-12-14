import QtQuick
import QtQuick.Controls

// The button that starts Stewart, shown while there is none to talk to: in the middle of an empty chat, or `docked` in
// the upper right corner beside a conversation. It is drawn by shaders/orb.frag.
Item {
    id: launcher

    property bool docked: false
    property bool starting: false
    property string problem: ""
    property real middle: height / 2 // of the chat, where it is when not docked
    signal clicked()

    readonly property real dockedWidth: dockedLabel.implicitWidth + 64 // of what it covers of the header

    property real dock: docked ? 1 : 0
    property real presence: Client.connected ? 0 : 1
    readonly property bool underway: starting || Client.connected // also while it disappears
    readonly property string label: underway ? "Starting Stewart…" : "Start Stewart"

    visible: presence > 0
    enabled: !Client.connected

    Behavior on dock { NumberAnimation { duration: 620; easing.type: Easing.InOutCubic } }
    Behavior on presence {
        SequentialAnimation {
            PauseAnimation { duration: Client.connected ? 260 : 0 } // it lights up before it goes
            NumberAnimation { duration: 520; easing.type: Easing.OutCubic }
        }
    }

    Connections {
        target: Client
        function onConnectedChanged() {
            if (Client.connected)
                burst.restart()
        }
    }

    AbstractButton {
        id: button

        // Where the logo is that takes its place, or a little higher
        readonly property real rest: launcher.middle - 21 - 21 * launcher.presence
        property real diameter: 132 + (30 - 132) * launcher.dock
        // In an arc from one place to the other
        x: launcher.width / 2 + (launcher.width - 37 - launcher.width / 2) * launcher.dock - width / 2 + lean.x
        y: rest + (26 - rest) * launcher.dock * launcher.dock - height / 2 + lean.y
        width: diameter
        height: diameter
        scale: (down ? 0.93 : 1) * (0.45 + 0.55 * launcher.presence)
        opacity: launcher.presence
        text: launcher.label
        Accessible.name: text
        onClicked: if (!launcher.starting) launcher.clicked()
        Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutBack } }

        HoverHandler {
            id: near
            margin: button.diameter / 2 // it notices the pointer before it is there
            cursorShape: button.hovered ? Qt.PointingHandCursor : Qt.ArrowCursor
        }

        QtObject { // it leans towards the pointer
            id: lean
            readonly property real reach: near.hovered ? 0.09 * (1 - launcher.dock) : 0
            property real x: (near.point.position.x - button.width / 2) * reach
            property real y: (near.point.position.y - button.height / 2) * reach
            Behavior on x { SpringAnimation { spring: 3; damping: 0.22; epsilon: 0.05 } }
            Behavior on y { SpringAnimation { spring: 3; damping: 0.22; epsilon: 0.05 } }
        }

        background: Item {
            ShaderEffect {
                id: orb
                anchors.centerIn: parent
                width: button.diameter * 3
                height: width

                readonly property real pixel: 6 / (width * Screen.devicePixelRatio)
                readonly property vector2d pointer: Qt.vector2d(lean.x, -lean.y).times(11 / button.diameter * 2)
                readonly property color accent: Theme.accent
                readonly property color warm: Theme.warm
                readonly property color cool: Theme.cool
                property real time: 0
                property real hover: button.hovered || button.visualFocus ? 1 : near.hovered ? 0.45 : 0
                property real power: launcher.underway ? 1 : 0
                property real burst: 0

                fragmentShader: "shaders/orb.frag.qsb"

                Behavior on hover { NumberAnimation { duration: 380; easing.type: Easing.OutCubic } }
                Behavior on power { NumberAnimation { duration: 900; easing.type: Easing.InOutCubic } }
                NumberAnimation on burst {
                    id: burst
                    running: false
                    from: 0.001
                    to: 1
                    duration: 780
                    easing.type: Easing.OutCubic
                    onFinished: orb.burst = 0
                }
                FrameAnimation {
                    running: launcher.visible
                    onTriggered: orb.time += Math.min(frameTime, 0.05) * (0.5 + 0.8 * orb.hover + 2.2 * orb.power)
                }
            }
        }
    }

    Column {
        anchors.horizontalCenter: parent.horizontalCenter
        y: launcher.middle + 74
        spacing: 8
        opacity: Math.max(0, 2 * launcher.presence - 1) * Math.max(0, 1 - 3 * launcher.dock)

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: launcher.label
            color: Theme.text
            font.pixelSize: 22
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
