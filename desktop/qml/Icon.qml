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
        "check": "M20 6L9 17l-5-5",
        "chevron-down": "M6 9l6 6 6-6",
        "chevron-right": "M9 18l6-6-6-6",
        "copy": "M10 8h10a2 2 0 0 1 2 2v10a2 2 0 0 1 -2 2H10a2 2 0 0 1 -2 -2V10a2 2 0 0 1 2 -2zM4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2",
        "mic": "M12 2a3 3 0 0 0 -3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0 -3 -3zM19 10v2a7 7 0 0 1 -14 0v-2M12 19v3",
        "panel": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1 -2 2H5a2 2 0 0 1 -2 -2V5a2 2 0 0 1 2 -2zM9 3v18",
        "plus": "M5 12h14M12 5v14",
        "square": "M7 6h10a1 1 0 0 1 1 1v10a1 1 0 0 1 -1 1H7a1 1 0 0 1 -1 -1V7a1 1 0 0 1 1 -1z",
        "trash": "M3 6h18M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2",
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
