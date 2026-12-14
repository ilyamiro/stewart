import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A number with - and + buttons; edited() is sent once the user pauses.
Rectangle {
    id: box

    property real value: 0
    property real min: -Infinity
    property real max: Infinity
    property real step: 1
    property bool whole: false
    property string unit: ""
    signal edited(real value)

    property real pending: NaN // typed with the buttons, not yet sent
    readonly property real shown: isNaN(pending) ? value : pending

    function clamp(number) {
        return Math.min(max, Math.max(min, number))
    }
    function format(number) {
        if (whole)
            return String(Math.round(number))
        return String(parseFloat(number.toFixed(3)))
    }
    function nudge(direction) {
        const next = clamp(shown + direction * step)
        pending = whole ? Math.round(next) : parseFloat(next.toFixed(3))
        input.text = format(pending)
        send.restart()
    }
    function commit() {
        const number = parseFloat(input.text.replace(",", "."))
        send.stop()
        if (isNaN(number) || !isFinite(number)) {
            pending = NaN
            input.text = format(value)
            return
        }
        const next = clamp(whole ? Math.round(number) : number)
        input.text = format(next)
        emit(next)
    }
    // Keeps showing the number until the new value arrives; settle undoes a refused change
    function emit(next) {
        if (next === value) {
            pending = NaN
            return
        }
        pending = next
        edited(next)
        settle.restart()
    }

    implicitWidth: 150
    implicitHeight: 32
    radius: 8
    color: Theme.background
    border.color: input.activeFocus ? Theme.accent : Theme.border

    onValueChanged: pending = NaN
    onShownChanged: if (!input.activeFocus) input.text = format(shown)
    Component.onCompleted: input.text = format(shown)
    Component.onDestruction: if (send.running) edited(pending)

    Timer {
        id: send
        interval: 250
        onTriggered: {
            if (!isNaN(box.pending))
                box.emit(box.pending)
        }
    }
    Timer {
        id: settle
        interval: 1500
        onTriggered: {
            box.pending = NaN
            input.text = box.format(box.value)
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 2
        spacing: 0

        AbstractButton {
            Layout.fillHeight: true
            implicitWidth: 28
            enabled: box.shown > box.min
            autoRepeat: true
            Accessible.name: "Decrease"
            onClicked: box.nudge(-1)
            background: Rectangle {
                radius: 6
                color: parent.hovered || parent.visualFocus ? Theme.hover : "transparent"
            }
            contentItem: Item {
                Icon {
                    anchors.centerIn: parent
                    name: "minus"
                    size: 14
                    color: parent.parent.enabled ? Theme.muted : Theme.border
                }
            }
        }

        TextInput {
            id: input
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            horizontalAlignment: TextInput.AlignHCenter
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.accentText
            font.pixelSize: 13
            selectByMouse: true
            inputMethodHints: Qt.ImhFormattedNumbersOnly
            Accessible.name: "Value"
            onEditingFinished: box.commit()
            onActiveFocusChanged: if (!activeFocus) text = box.format(box.shown)
            Keys.onUpPressed: box.nudge(1)
            Keys.onDownPressed: box.nudge(-1)
        }

        Text {
            visible: box.unit !== ""
            Layout.rightMargin: 4
            text: box.unit
            textFormat: Text.PlainText
            color: Theme.faint
            font.pixelSize: 13
        }

        AbstractButton {
            Layout.fillHeight: true
            implicitWidth: 28
            enabled: box.shown < box.max
            autoRepeat: true
            Accessible.name: "Increase"
            onClicked: box.nudge(1)
            background: Rectangle {
                radius: 6
                color: parent.hovered || parent.visualFocus ? Theme.hover : "transparent"
            }
            contentItem: Item {
                Icon {
                    anchors.centerIn: parent
                    name: "plus"
                    size: 14
                    color: parent.parent.enabled ? Theme.muted : Theme.border
                }
            }
        }
    }
}
