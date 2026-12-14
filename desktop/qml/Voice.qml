import QtQuick

// The user's voice while it is heard, as bars or a wave (a setting); something still until there is one.
// `wide` is the one across the whole chat, which rises from its lower edge and is not seen while it is quiet.
ShaderEffect {
    id: voice

    property bool active: true
    property bool wide: false
    property real ground: 0 // wide: what is in front of it there, and has to be risen above
    readonly property bool heard: active && Client.voice.length > 0

    readonly property vector2d size: Qt.vector2d(width, height)
    readonly property real across: wide ? 1 : 0
    readonly property real wave: Client.values["desktop.visualizer"] === "wave" ? 1 : 0
    readonly property color accent: Theme.accent
    readonly property color warm: Theme.warm
    readonly property color cool: Theme.cool
    readonly property color quiet: Theme.track
    property real time: 0
    property real speaking: heard ? 1 : 0
    property real loud0: Client.voice[0] ?? 0
    property real loud1: Client.voice[1] ?? 0
    property real loud2: Client.voice[2] ?? 0
    property real loud3: Client.voice[3] ?? 0
    property real loud4: Client.voice[4] ?? 0

    // As long as it takes until the next loudness comes, so that it never rests while there is a voice.
    component Follow: NumberAnimation { duration: voice.heard ? 90 : 350; easing.type: Easing.OutQuad }

    implicitWidth: 91 // 13 bars
    implicitHeight: 36
    visible: !wide || speaking > 0
    fragmentShader: "shaders/voice.frag.qsb"
    Accessible.role: Accessible.Indicator
    Accessible.name: heard ? "Hearing you" : "Microphone"

    Behavior on speaking { NumberAnimation { duration: voice.heard ? 180 : 450; easing.type: Easing.OutCubic } }
    Behavior on loud0 { Follow {} }
    Behavior on loud1 { Follow {} }
    Behavior on loud2 { Follow {} }
    Behavior on loud3 { Follow {} }
    Behavior on loud4 { Follow {} }

    FrameAnimation {
        running: voice.visible && voice.speaking > 0
        onTriggered: voice.time += frameTime
    }
}
