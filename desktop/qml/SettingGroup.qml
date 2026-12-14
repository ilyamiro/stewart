import QtQuick
import QtQuick.Layouts

// A titled card of settings.
ColumnLayout {
    id: group

    property string title
    property var fields: []

    visible: !rows.empty
    spacing: 10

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
        implicitHeight: rows.implicitHeight + 8
        radius: Theme.radius
        color: Theme.surface

        SettingRows {
            id: rows
            y: 4
            width: parent.width
            fields: group.fields
        }
    }
}
