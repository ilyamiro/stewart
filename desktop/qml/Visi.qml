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

    property bool paused: false
    property var engine: null
    property bool typing: false // the user, just now
    property bool running: false // a command of the agent
    property var levels: [] // how loud the sound that is playing is, every `step` milliseconds since `began`
    property real step: 40
    property real began: 0

    // Coalesce high-frequency pointer events so high-polling mice only update once per rendered frame.
    property bool pointerDirty: false
    property bool pointerAway: false
    property real pointerX: 0
    property real pointerY: 0
    property real lastWidth: -1
    property real lastHeight: -1
    property real lastRatio: -1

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
    active: visible && !paused
    Accessible.role: Accessible.Graphic
    Accessible.name: "Stewart"

    // Driven by Qt's vsync-locked animation driver: native vsync (0) while moving or acting, exact vsync divisor at rest.
    rate: lively.running || activity !== "idle" ? 0
        : Window.active ? 72 : 30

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
        if (!engine)
            return
        const dpr = Screen.devicePixelRatio
        if (width !== lastWidth || height !== lastHeight || dpr !== lastRatio) {
            lastWidth = width
            lastHeight = height
            lastRatio = dpr
            engine.resize(width, height, dpr)
        }
        if (pointerDirty) {
            pointerDirty = false
            if (pointerAway)
                engine.pointerLeft()
            else
                engine.pointer(pointerX, pointerY)
        }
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
            visi.engine?.lookAround()
        }
    }

    HoverHandler {
        parent: visi.Window.contentItem
        enabled: !visi.paused
        onPointChanged: {
            const at = visi.mapFromItem(parent, point.position)
            visi.pointerX = at.x
            visi.pointerY = at.y
            visi.pointerAway = false
            visi.pointerDirty = true
            if (!lively.running)
                lively.start()
            else
                lively.restart()
        }
        onHoveredChanged: if (!hovered) {
            visi.pointerAway = true
            visi.pointerDirty = true
        }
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
            visi.engine?.visi.accent() // one gesture for each sentence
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
