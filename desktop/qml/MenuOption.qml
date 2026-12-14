import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

AbstractButton {
    id: option

    property bool current: false

    implicitHeight: 34

    background: ButtonSurface {
        button: option
        radius: 8
    }
    contentItem: RowLayout {
        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 10
            text: option.text
            textFormat: Text.PlainText
            color: Theme.text
            font.pixelSize: 13
            elide: Text.ElideRight
        }
        Icon {
            Layout.rightMargin: 8
            visible: option.current
            name: "check"
            size: 14
            color: Theme.accent
        }
    }
}
