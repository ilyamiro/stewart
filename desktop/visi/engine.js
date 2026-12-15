// A visi and its drawing, for qml/Visi.qml.
import { createVisi } from "./src/core/state.ts"
import { mount } from "./src/core/render.ts"
import { FLOATS } from "./src/core/layout.ts"
import { frame, tell, window } from "./host.js"

// `table(width, height, bytes)` is given the picture with the outline of the head and body.
export function create(options, table) {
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
        frame, // (milliseconds)
        resize(width, height, ratio) {
            canvas.clientWidth = view.width = width
            canvas.clientHeight = view.height = height
            window.devicePixelRatio = ratio
        },
        // All in the item's coordinates
        pointer: (x, y) => tell("pointermove", { clientX: x, clientY: y }),
        pointerLeft: () => tell("pointerleave"),
        lookAt(x, y) {
            spot.x = x
            spot.y = y
            mounted.update({ target: { current: element } })
        },
        lookAround: () => mounted.update({})
    }
}
