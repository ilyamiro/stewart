pragma Singleton
import QtQuick

// Elevation is shown by lighter surfaces, not by outlines: sidebar < background < surface < raised.
QtObject {
    readonly property color sidebar: "#131217"
    readonly property color background: "#1a191e"
    readonly property color surface: "#232228" // cards
    readonly property color raised: "#2f2d36" // controls on cards, menus
    readonly property color focused: "#3b3845" // a text field being edited
    readonly property color selected: "#2b2738" // the open page or chat
    readonly property color track: "#4a4754" // switches that are off, scroll bars
    readonly property color text: "#ecebf1"
    readonly property color muted: "#a5a2b0"
    readonly property color faint: "#827f8f"
    readonly property color accent: "#a78bfa" // the purple of Stewart's logo
    readonly property color warm: "#f39ad6" // beside the accent, in what glows
    readonly property color cool: "#7fb2ff"
    readonly property color accentText: "#17151d"
    readonly property color success: "#7cc99b"
    readonly property color error: "#f0827f"

    readonly property string mono: "JetBrains Mono"
    readonly property string icons: "Symbols Nerd Font" // of what was done, see api/shown.py
    readonly property int radius: 16 // of cards
    readonly property int controlRadius: 10
    readonly property int windowRadius: 20 // of the settings
    readonly property int column: 760 // the widest a conversation gets
}
