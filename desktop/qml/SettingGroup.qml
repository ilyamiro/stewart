import QtQuick

// A titled card of settings.
Column {
    id: group

    property string title
    property var fields: []

    visible: !rows.empty
    spacing: 10

    Text {
        width: group.width
        visible: group.title !== ""
        text: group.title
        textFormat: Text.PlainText
        color: Theme.muted
        font.pixelSize: 13
        font.weight: Font.DemiBold
        wrapMode: Text.Wrap
    }

    Rectangle {
        width: group.width
        height: rows.height + 8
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
