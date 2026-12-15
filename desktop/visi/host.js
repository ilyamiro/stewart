// What visi expects of a browser and Qt's JavaScript engine does not have. build.mjs puts it in place of the globals.

const listeners = {}
const listen = (name, listener) => { (listeners[name] ??= []).push(listener) }
export const tell = (name, event) => listeners[name]?.forEach(listener => listener(event))

export const window = { devicePixelRatio: 1, addEventListener: listen, removeEventListener() {} }
export const document = { documentElement: { addEventListener: listen, removeEventListener() {} } }

let draw = null
export const requestAnimationFrame = callback => { draw = callback }
export const cancelAnimationFrame = () => { draw = null }

// Timers only matter for what is drawn, so they are looked at before each frame.
let timers = []
export const setTimeout = (callback, delay) => {
    const timer = { callback, due: Date.now() + delay }
    timers.push(timer)
    return timer
}
export const clearTimeout = timer => { timers = timers.filter(other => other !== timer) }

export function frame(now) {
    if (timers.length > 0) {
        const due = timers.filter(timer => timer.due <= Date.now())
        timers = timers.filter(timer => !due.includes(timer))
        due.forEach(timer => timer.callback())
    }
    draw?.(now)
}

// Newer than Qt's engine
export const flat = lists => [].concat(...lists)
export const flatMap = (list, callback) => flat(list.map(callback))
export const fromEntries = entries => entries.reduce((object, [key, value]) => { object[key] = value; return object }, {})
