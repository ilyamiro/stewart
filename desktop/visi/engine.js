// A visi and its drawing, for qml/Visi.qml.
import { createVisi } from "./src/core/state.ts"
import { mount } from "./src/core/render.ts"
import { FLOATS } from "./src/core/layout.ts"
import { FIT } from "./src/core/data.ts"
import { FIGURES, FIGURE_NAMES, figureFor } from "./src/core/parts/figure.ts"
import { enter, frame, fromEntries, newHost, tell, window } from "./host.js"

// How wide the shoulders of each figure are, as a share of the height of the item
export const widths = fromEntries(FIGURE_NAMES.map(name => [name, 2 * figureFor(FIGURES[name]).widest * FIT.height]))

// `table(width, height, bytes)` is given the picture with the outlines of the head and body, again while it turns into
// another figure.
export function create(options, table) {
    const host = newHost()
    enter(host)
    const visi = createVisi(options)
    const uniforms = new Float32Array(FLOATS)
    const gl = { uniforms, table, clearColor() {}, viewport() {}, clear() {}, drawArrays() {} }
    const canvas = { clientWidth: 0, clientHeight: 0, getContext: () => gl, getBoundingClientRect: () => view }
    const view = { left: 0, top: 0, width: 0, height: 0 }
    const spot = { x: 0, y: 0 }
    const element = { // of a page; what is looked at
        isConnected: true,
        getBoundingClientRect: () => ({ left: spot.x, top: spot.y, width: 1, height: 1 })
    }
    const mounted = mount(canvas, visi)
    return {
        visi,
        uniforms: uniforms.buffer,
        frame(milliseconds) {
            enter(host)
            frame(milliseconds)
        },
        resize(width, height, ratio) {
            canvas.clientWidth = view.width = width
            canvas.clientHeight = view.height = height
            window.devicePixelRatio = ratio
        },
        // All in the item's coordinates
        pointer(x, y) {
            enter(host)
            tell("pointermove", { clientX: x, clientY: y })
        },
        pointerLeft() {
            enter(host)
            tell("pointerleave")
        },
        lookAt(x, y) {
            spot.x = x
            spot.y = y
            mounted.update({ target: { current: element } })
        },
        lookAround: () => mounted.update({})
    }
}
