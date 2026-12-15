// What visi expects of a browser and Qt's JavaScript engine does not have. build.mjs puts it in place of the globals.

// Each visi has its own, which is entered before anything is done with it.
let host = null
export const newHost = () => ({ listeners: {}, draw: null })
export const enter = other => { host = other }

const listen = (name, listener) => { (host.listeners[name] ??= []).push(listener) }
export const tell = (name, event) => host.listeners[name]?.forEach(listener => listener(event))

export const window = { devicePixelRatio: 1, addEventListener: listen, removeEventListener() {} }
export const document = { documentElement: { addEventListener: listen, removeEventListener() {} } }

export const requestAnimationFrame = callback => { host.draw = callback }
export const cancelAnimationFrame = () => { host.draw = null }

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
    host.draw?.(now)
}

// Newer than Qt's engine
export const flat = lists => [].concat(...lists)
export const flatMap = (list, callback) => flat(list.map(callback))
export const fromEntries = entries => entries.reduce((object, [key, value]) => { object[key] = value; return object }, {})
