import QtQuick
import QtQuick.Shapes

// An icon of the Lucide set (https://lucide.dev, ISC licence).
Item {
    id: icon

    required property string name
    property color color: Theme.muted
    property int size: 16

    readonly property var paths: ({
        "arrow-up": "M5 12l7-7 7 7M12 19V5",
        "blocks": "M15 3h5a1 1 0 0 1 1 1v5a1 1 0 0 1 -1 1h-5a1 1 0 0 1 -1 -1V4a1 1 0 0 1 1 -1zM10 21V8a1 1 0 0 0 -1 -1H4a1 1 0 0 0 -1 1v12a1 1 0 0 0 1 1h12a1 1 0 0 0 1 -1v-5a1 1 0 0 0 -1 -1H3",
        "check": "M20 6L9 17l-5-5",
        "chevron-down": "M6 9l6 6 6-6",
        "chevron-right": "M9 18l6-6-6-6",
        "copy": "M10 8h10a2 2 0 0 1 2 2v10a2 2 0 0 1 -2 2H10a2 2 0 0 1 -2 -2V10a2 2 0 0 1 2 -2zM4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2",
        "eye": "M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0 -6z",
        "message": "M21 15a2 2 0 0 1 -2 2H7l-4 4V5a2 2 0 0 1 2 -2h14a2 2 0 0 1 2 2z",
        "mic": "M12 2a3 3 0 0 0 -3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0 -3 -3zM19 10v2a7 7 0 0 1 -14 0v-2M12 19v3",
        "minus": "M5 12h14",
        "moon": "M12 3a6 6 0 0 0 9 9 9 9 0 1 1 -9 -9z",
        "panel": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1 -2 2H5a2 2 0 0 1 -2 -2V5a2 2 0 0 1 2 -2zM9 3v18",
        "pin": "M12 17v5M9 10.76a2 2 0 0 1 -1.11 1.79l-1.78 .9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1 -1v-.76a2 2 0 0 0 -1.11 -1.79l-1.78 -.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1 -1 2 2 0 0 0 0 -4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z",
        "play": "M7 4l13 8-13 8z",
        "plus": "M5 12h14M12 5v14",
        "power": "M12 2v10M18.4 6.6a9 9 0 1 1 -12.77 .04",
        "reset": "M3 12a9 9 0 1 0 9 -9 9.75 9.75 0 0 0 -6.74 2.74L3 8M3 3v5h5",
        "search": "M11 3a8 8 0 1 0 0 16 8 8 0 0 0 0 -16zM21 21l-4.3-4.3",
        "settings": "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0 -6zM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06 .06a2 2 0 1 1 -2.83 2.83l-.06 -.06a1.65 1.65 0 0 0 -1.82 -.33 1.65 1.65 0 0 0 -1 1.51V21a2 2 0 0 1 -4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0 -1.82 .33l-.06 .06a2 2 0 1 1 -2.83 -2.83l.06 -.06a1.65 1.65 0 0 0 .33 -1.82 1.65 1.65 0 0 0 -1.51 -1H3a2 2 0 0 1 0 -4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0 -.33 -1.82l-.06 -.06a2 2 0 1 1 2.83 -2.83l.06 .06a1.65 1.65 0 0 0 1.82 .33H9a1.65 1.65 0 0 0 1 -1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82 -.33l.06 -.06a2 2 0 1 1 2.83 2.83l-.06 .06a1.65 1.65 0 0 0 -.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0 -1.51 1z",
        "sliders": "M4 6h10M18 6h2M16 4v4M4 12h2M10 12h10M8 10v4M4 18h8M16 18h4M14 16v4",
        "terminal": "M4 17l6-6-6-6M12 19h8",
        "trash": "M3 6h18M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2",
        "volume": "M11 5L6 9H3v6h3l5 4zM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14",
        "waveform": "M2 10v3M6 6v11M10 3v18M14 8v7M18 5v13M22 10v3",
        "x": "M18 6L6 18M6 6l12 12"
    })

    implicitWidth: size
    implicitHeight: size

    Shape {
        width: 24
        height: 24
        scale: icon.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: icon.color
            strokeWidth: 2
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: icon.paths[icon.name] }
        }
    }
}
