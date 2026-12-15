import QtQuick
import "visi.mjs" as Engine

// Stewart's face: visi (https://github.com/joshkim456/visi, see visi/build.mjs). What it does follows from what Stewart is
// doing. What it feels comes from what happens: something failed, or the agent put a feeling into its answer
// (plugins/antigravity/prompt.txt). Most of the time nothing does, and it rests.
VisiCanvas {
    id: visi

    readonly property string figure: Engine.widths[Client.values["desktop.figure"]] ? Client.values["desktop.figure"] : "visitor"
    readonly property real breadth: Engine.widths[figure] // of its shoulders, as a share of the height
    readonly property bool ready: Client.settings.pages !== undefined || Client.settingsError !== "" // the figure is known

    property var engine: null
    property bool typing: false // the user, just now
    property bool running: false // a command of the agent
    property var levels: [] // how loud the sound that is playing is, every `step` milliseconds since `began`
    property real step: 40
    property real began: 0

    readonly property string activity: Client.status.speaking ? "speak"
        : Client.voice.length > 0 || Client.partial !== "" || typing ? "listen"
        : Client.status.thinking ? (running ? "work" : "think")
        : "idle"
    readonly property string mood: Client.connected && Client.status.mic !== "asleep" ? "neutral" : "calm"

    // Looks at an item, and after a while around again.
    function watch(item) {
        const at = mapFromItem(item, 40, item.height / 2)
        engine.lookAt(at.x, at.y)
        typing = true
        watching.restart()
        lively.restart()
    }

    function feel(feeling, seconds) {
        engine.visi.feel(feeling, { hold: seconds })
        lively.restart()
    }

    height: 475
    width: (breadth + 0.16) * height // with room to sway
    opacity: !ready ? 0 : Client.connected ? 1 : 0.5
    Accessible.role: Accessible.Graphic
    Accessible.name: "Stewart"

    // Every frame has the whole window drawn again, so there are only as many as the movement needs.
    rate: lively.running || activity === "speak" || activity === "listen" ? 60
        : activity !== "idle" ? 30 : Window.active ? 24 : 12

    Component.onCompleted: {
        engine = Engine.create({ figure }, (width, height, bytes) => visi.setOutline(width, height, bytes))
        engine.visi.setRestingMood(mood)
        engine.visi[activity]()
    }
    onFigureChanged: {
        engine?.visi.character({ figure })
        lively.restart()
    }
    onMoodChanged: engine?.visi.setRestingMood(mood)
    onActivityChanged: {
        if (engine)
            engine.visi[activity]()
        lively.restart()
    }
    onFrame: now => {
        engine.resize(width, height, Screen.devicePixelRatio)
        if (activity === "speak")
            engine.visi.voice(levels[Math.floor((Date.now() - began) / step)] ?? 0)
        engine.frame(now)
        draw(engine.uniforms)
    }

    Behavior on opacity { NumberAnimation { duration: 700 } }

    Timer { id: lively; interval: 1200 } // something is changing
    Timer {
        id: watching
        interval: 1500
        onTriggered: {
            visi.typing = false
            visi.engine.lookAround()
        }
    }

    HoverHandler {
        parent: visi.Window.contentItem
        onPointChanged: {
            const at = visi.mapFromItem(parent, point.position)
            visi.engine?.pointer(at.x, at.y)
            lively.restart()
        }
        onHoveredChanged: if (!hovered) visi.engine?.pointerLeft()
    }

    Connections {
        target: Client
        function onConnectedChanged() {
            if (Client.connected)
                visi.feel("warm", 4)
        }
        function onStatusChanged() {
            if (!Client.status.speaking)
                visi.levels = []
            if (!Client.status.thinking)
                visi.running = false
        }
        function onSounded(levels, step) {
            visi.levels = levels
            visi.step = step * 1000
            visi.began = Date.now()
            visi.engine.visi.accent() // one gesture for each sentence
        }
        function onHappened(message) {
            if (message.type === "tool")
                visi.running = message.state === "running"
            if (message.state === "error" || message.type === "unmatched")
                visi.feel("unsure", 3)
            else if (message.feeling)
                visi.feel(message.feeling, Math.min(4 + message.text.length / 15, 14)) // about as long as it is spoken
        }
    }
}
