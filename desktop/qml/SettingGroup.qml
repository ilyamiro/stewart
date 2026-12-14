import QtQuick
import QtQuick.Layouts

// A titled card of settings.
ColumnLayout {
    id: group

    property string title
    property var fields: []

    visible: !rows.empty
    spacing: 8

    Text {
        visible: group.title !== ""
        text: group.title
        textFormat: Text.PlainText
        color: Theme.muted
        font.pixelSize: 13
        font.weight: Font.DemiBold
    }

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: rows.implicitHeight + 2
        radius: Theme.radius
        color: Theme.surface
        border.color: Theme.border
        clip: true

        SettingRows {
            id: rows
            x: 1
            y: 1
            width: parent.width - 2
            fields: group.fields
        }
    }
}
