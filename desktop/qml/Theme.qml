pragma Singleton
import QtQuick

QtObject {
    readonly property color background: "#1c1b20"
    readonly property color sidebar: "#151419"
    readonly property color surface: "#26252c"
    readonly property color hover: "#302e38"
    readonly property color border: "#36343f"
    readonly property color text: "#ecebf1"
    readonly property color muted: "#a09dac"
    readonly property color faint: "#7d7a8a"
    readonly property color accent: "#a78bfa" // the purple of Stewart's logo
    readonly property color accentText: "#17151d"
    readonly property color success: "#7cc99b"
    readonly property color error: "#f0827f"

    readonly property string mono: "JetBrains Mono"
    readonly property int radius: 10
    readonly property int column: 760 // the widest a conversation gets
}
