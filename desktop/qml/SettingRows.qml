pragma ComponentBehavior: Bound
import QtQuick

// Settings one below another with lines between them, without those that have no effect as the others are set.
Column {
    id: rows

    property var fields: []
    property bool lineAbove: false // also above the first one

    // By index; `visible` cannot tell, as it is false for everything in a hidden parent.
    readonly property var relevant: fields.map(field => field.when.every(c => c.values.includes(Client.values[c.key])))
    readonly property bool empty: !relevant.includes(true)

    Repeater {
        model: rows.fields

        delegate: Column {
            id: cell
            required property var modelData
            required property int index

            width: rows.width
            visible: rows.relevant[index] === true

            Rectangle {
                visible: rows.lineAbove || cell.index !== rows.relevant.indexOf(true)
                width: rows.width
                height: 1
                color: Theme.border
            }
            SettingRow {
                width: rows.width
                field: cell.modelData
            }
        }
    }
}
