pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Shows the agent's model and how much it thinks, and switches them.
// The agent lists each model once per thinking level, named in its title: "Gemini 4 Neon (High)".
RowLayout {
    id: picker

    readonly property string current: Client.status.agent ?? ""
    readonly property var levels: ["minimal", "low", "medium", "high", "xhigh", "max"]
    // [{title, variants: [{value, level}]}], with the variants from the least thinking to the most
    readonly property var models: {
        const grouped = []
        for (const { value, title } of Client.status.models ?? []) {
            const parts = title.match(/^(.+) \((\w+)\)$/)
            const levelled = parts !== null && levels.includes(parts[2].toLowerCase())
            const name = levelled ? parts[1] : title
            let model = grouped.find(model => model.title === name)
            if (!model)
                grouped.push(model = { title: name, variants: [] })
            model.variants.push({ value: value, level: levelled ? parts[2] : "Default" })
        }
        for (const model of grouped)
            model.variants.sort((a, b) => rank(a) - rank(b))
        return grouped
    }
    readonly property int modelIndex: models.findIndex(model => model.variants.some(variant => variant.value === current))
    readonly property var variants: models[modelIndex]?.variants ?? []
    readonly property int variantIndex: variants.findIndex(variant => variant.value === current)

    function rank(variant) {
        return levels.indexOf(variant.level.toLowerCase())
    }

    // Keeps the thinking level, or takes the nearest one the model has.
    function pickModel(index) {
        const wanted = variantIndex < 0 ? -1 : rank(variants[variantIndex])
        const level = wanted < 0 ? levels.indexOf("medium") : wanted
        const nearest = models[index].variants.reduce((best, variant) =>
            Math.abs(rank(variant) - level) < Math.abs(rank(best) - level) ? variant : best)
        pick(nearest.value)
    }

    function pick(value) {
        if (value !== current)
            Client.setValue("plugins.antigravity.model", value)
    }

    spacing: 0

    PickerButton {
        id: modelButton
        text: picker.models[picker.modelIndex]?.title ?? picker.current
        Accessible.name: "Model: " + text
        menu: PopupMenu {
            id: modelMenu
            parent: modelButton
            y: -height - 6
            width: 220
            height: Math.min(list.contentHeight + 12, 380)
            transformOrigin: Popup.BottomLeft
            onOpened: list.positionViewAtIndex(Math.max(0, picker.modelIndex), ListView.Center)

            contentItem: ListView {
                id: list
                model: picker.models
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                ScrollBar.vertical: Scroll {}

                delegate: MenuOption {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    text: modelData.title
                    current: index === picker.modelIndex
                    onClicked: {
                        modelMenu.close()
                        picker.pickModel(index)
                    }
                }
            }
        }
    }
    PickerButton {
        id: effortButton
        visible: picker.variants.length > 1
        text: picker.variants[picker.variantIndex]?.level ?? ""
        Accessible.name: "Effort: " + text
        menu: EffortMenu {
            parent: effortButton
            y: -height - 6
            transformOrigin: Popup.BottomLeft
            levels: picker.variants.map(variant => variant.level)
            currentIndex: picker.variantIndex
            onPicked: index => picker.pick(picker.variants[index]?.value ?? picker.current)
        }
    }
}
