// Made by visi/build.mjs from https://github.com/joshkim456/visi (MIT, see visi/LICENSE), a33c738. Do not edit.
var __defProp = Object.defineProperty;
var __defProps = Object.defineProperties;
var __getOwnPropDescs = Object.getOwnPropertyDescriptors;
var __getOwnPropSymbols = Object.getOwnPropertySymbols;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __propIsEnum = Object.prototype.propertyIsEnumerable;
var __defNormalProp = (obj, key, value) => key in obj ? __defProp(obj, key, { enumerable: true, configurable: true, writable: true, value }) : obj[key] = value;
var __spreadValues = (a, b) => {
  for (var prop in b || (b = {}))
    if (__hasOwnProp.call(b, prop))
      __defNormalProp(a, prop, b[prop]);
  if (__getOwnPropSymbols)
    for (var prop of __getOwnPropSymbols(b)) {
      if (__propIsEnum.call(b, prop))
        __defNormalProp(a, prop, b[prop]);
    }
  return a;
};
var __spreadProps = (a, b) => __defProps(a, __getOwnPropDescs(b));

// host.js
var host = null;
var newHost = () => ({ listeners: {}, draw: null });
var enter = (other) => {
  host = other;
};
var listen = (name, listener) => {
  var _a, _b;
  ((_b = (_a = host.listeners)[name]) != null ? _b : _a[name] = []).push(listener);
};
var tell = (name, event) => {
  var _a;
  return (_a = host.listeners[name]) == null ? void 0 : _a.forEach((listener) => listener(event));
};
var window = { devicePixelRatio: 1, addEventListener: listen, removeEventListener() {
} };
var document = { documentElement: { addEventListener: listen, removeEventListener() {
} } };
var requestAnimationFrame = (callback) => {
  host.draw = callback;
};
var cancelAnimationFrame = () => {
  host.draw = null;
};
var timers = [];
var setTimeout = (callback, delay) => {
  const timer = { callback, due: Date.now() + delay };
  timers.push(timer);
  return timer;
};
var clearTimeout = (timer) => {
  timers = timers.filter((other) => other !== timer);
};
function frame(now) {
  var _a;
  if (timers.length > 0) {
    const due = timers.filter((timer) => timer.due <= Date.now());
    timers = timers.filter((timer) => !due.includes(timer));
    due.forEach((timer) => timer.callback());
  }
  (_a = host.draw) == null ? void 0 : _a.call(host, now);
}
var flat = (lists) => [].concat(...lists);
var flatMap = (list, callback) => flat(list.map(callback));
var fromEntries = (entries) => entries.reduce((object, [key, value]) => {
  object[key] = value;
  return object;
}, {});

// src/core/data.ts
var DEFAULTS = {
  fur: 0.4,
  flow: 0.2,
  ballSize: 0.7,
  spikeSize: 1.3,
  waveLength: 0.6,
  spins: 2,
  chin: 0.45,
  glow: 0.7,
  soft: 0.5
};
var CHIN_DRAWN = 0.45;
var SPIKINESS = 0.3;
var SPROUTS_FULL = 0.3;
var PALING_FULL = 0.1;
var FIT = { height: 0.92, width: 2 };
var HEAD_RAMP = [
  [0.74, 0.6, 0.8],
  [0.74, 0.4, 0.62],
  [0.94, 0.36, 0.5],
  [0.96, 0.4, 0.4],
  [0.97, 0.55, 0.22],
  [1, 0.9, 0.12]
];
var ORANGE = [0.97, 0.5, 0.13];
var YELLOW = [1, 0.86, 0.25];
var BODY_PATCHES = [
  { x: 0, depth: 0.03, radius: 0.05, color: ORANGE },
  { x: -0.25, depth: 0.03, radius: 0.035, color: YELLOW },
  { x: 0.25, depth: 0.03, radius: 0.035, color: YELLOW },
  { x: 0, depth: 0.11, radius: 0.085, color: ORANGE },
  { x: -0.62, depth: 0.21, radius: 0.12, color: [0.64, 0.55, 0.84] },
  { x: 0.77, depth: 0.22, radius: 0.11, color: [0.72, 0.64, 0.88] },
  { x: 0.3, depth: 0.25, radius: 0.085, color: [0.8, 0.76, 0.42] },
  { x: -0.53, depth: 0.33, radius: 0.13, color: [0.5, 0.62, 0.86] },
  { x: 0.3, depth: 0.35, radius: 0.12, color: [0.56, 0.82, 0.62] },
  { x: 0, depth: 0.47, radius: 0.16, color: [0.5, 0.82, 0.86] }
];
var PATCH_BODY = 0.34;
var BALL = {
  centre: { x: 0, y: 0 },
  /** At ball size 1. */
  radius: 0.125,
  /** Angle between neighbouring spikes at spike size 1, in radians. */
  spikeGap: 0.045,
  /** How far the tallest spike stands out at Spikes 1, as a share of the radius. */
  spikeHeight: 0.2,
  /** How much of the change happens in a second at full pace, how sharply it eases in, and how sharply it lands. */
  pace: 0.78,
  ease: 7,
  landing: 6,
  /** How much of the spin happens in a second at full pace, and how sharply it lands. */
  spinPace: 0.6,
  spinLanding: 5,
  /** The jiggle: how fast it rings, how soon it dies away (1 would not ring at all), and how hard a change of shape pushes it. */
  wobbleHz: 2.3,
  wobbleDamping: 0.17,
  wobblePush: 0.55,
  /** How much turning to the pointer flattens the ball, and the knock each new wave gives it. */
  stirPush: 0.07,
  waveKnock: 2.2,
  /** How fast a wave's front crosses the ball at no interest and at full interest, in radii a second. */
  wavePace: [0.8, 1.5],
  /** Where a wave's front has to be before the next sets off, in radii from the middle. */
  waveGap: 0.2,
  /** The eyes on the ball reach at most this share of its radius from its middle. */
  eyeReach: 0.64,
  /** The eyes' centres sit at most this share of the radius above or below the ball's middle. */
  eyeRise: 0.2
};
var BLINK_LENGTH = 0.11;
var EYE_SPEED = { shut: 30, open: 12 };
var GAZE_REACH = { x: 0.108, y: 0.048 };
var BODY_SWAY = 0.035;
var LEAN_ZOOM = 0.06;
var HEAD_REACH = { x: 0.03, y: 0.022 };
var DRIFT = { swing: 24, slide: 0.2, wander: 0.1 };
var POP = { hz: 3.1, damping: 0.3, kick: 9 };
var POP_REACH = 0.5;
var POP_FULL = 0.35;
var PACE = 1.15;
var FUR_HEIGHT = 0.022;
var MORPH_TIME = 0.5;
var WORK_WAIT = 0.6;
var SPROUT_HEAD = 0.155;

// src/core/feelings.ts
var FEELING_NAMES = ["calm", "warm", "curious", "unsure", "delighted", "startled", "angry", "deflated", "docile", "disdainful", "neutral"];
function turned(color, degrees) {
  const [r, g, b] = color;
  const y = 0.299 * r + 0.587 * g + 0.114 * b;
  const i = 0.596 * r - 0.274 * g - 0.322 * b;
  const q = 0.211 * r - 0.523 * g + 0.312 * b;
  const a = degrees * Math.PI / 180;
  const i2 = Math.cos(a) * i - Math.sin(a) * q;
  const q2 = Math.sin(a) * i + Math.cos(a) * q;
  const clamp3 = (v) => Math.min(1, Math.max(0, v));
  return [clamp3(y + 0.956 * i2 + 0.621 * q2), clamp3(y - 0.272 * i2 - 0.647 * q2), clamp3(y - 1.106 * i2 + 1.703 * q2)];
}
var PATCH_PART = [0, 0, 0, 0, 1, 1, 1, 2, 2, 2];
var PATCH_SHADE = [0, 0.12, 0.12, -0.04, 0, 0.1, -0.08, 0.06, -0.06, 0];
function bodyFrom(chest, shoulders, base) {
  const parts = [chest, shoulders, base];
  return flatMap(PATCH_PART, (part, i) => parts[part].map((v) => Math.min(1, Math.max(0, v + PATCH_SHADE[i]))));
}
var EYES_OPEN = { eyeWide: 1, eyeTall: 1, eyeTilt: 0, eyeSize: 1, uneven: 0, lidTop: 2, lidTopLean: 0, lidBottom: 2, lidBottomLean: 0, glow: 1, gazeX: 0, gazeY: 0 };
var AT_REST = { headWide: 1, headTall: 1, shoulders: 1, chin: 0, sag: 0, lift: 0, nod: 0, roll: 0, lean: 0, sprout: 0, sproutAt: 0, sproutSpread: 0.3, sproutTall: 0.08, sproutFat: 0.02, sproutBud: 0, sproutBeat: 4, sproutDroop: 0, sproutCount: 7, sproutUp: 0, sproutJolt: 0, fur: 0.5, furPace: 0.6, furLength: 0.6, furUp: 0, furRag: 1, furFine: 1, furOften: 0.8, flowX: 0.5, flowY: 0.5, swirl: 0.2, flowPace: 1, hue: 0, hueTake: 1, bounce: 0, dart: 0, tremble: 0, pop: 0 };
var FEELINGS = {
  // Blues, deep at the crown and pale at the chin.
  calm: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [0.2, 0.3, 0.78, 0.22, 0.42, 0.9, 0.26, 0.55, 0.96, 0.36, 0.68, 0.98, 0.5, 0.8, 0.99, 0.68, 0.9, 1],
    body: bodyFrom([0.55, 0.8, 0.98], [0.36, 0.56, 0.94], [0.34, 0.4, 0.86]),
    // Low spikes and unhurried waves from every side. The colours drift up and across.
    fur: 0.5,
    furPace: 0.6,
    furLength: 0.6
  }),
  // Lilac down to yellow. The lower lids rise as cheeks push them when smiling and cut the bottom of each eye off flat, on every head.
  warm: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: flat(HEAD_RAMP),
    body: flatMap(BODY_PATCHES, (patch) => [...patch.color]),
    eyeWide: 1.18,
    eyeTilt: -19,
    eyeSize: 1.12,
    lidBottom: 0.3,
    lidBottomLean: 0.2,
    headWide: 1.05,
    headTall: 0.98,
    chin: 0.25,
    shoulders: 1.02,
    sag: 0.012,
    nod: 0.04,
    roll: 0.06,
    lean: 0.02,
    pop: -0.5,
    // Soft low waves. The colours rise slowly.
    fur: 0.4,
    furPace: 0.4,
    furRag: 0.6,
    furFine: 1.1,
    furOften: 0.5,
    furLength: 0.9,
    flowX: 0.2,
    flowY: 0.7,
    swirl: 0.3
  }),
  // Violet through cyan to lime. The head tips over and one eye opens wider than the other.
  curious: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [0.72, 0.55, 0.96, 0.55, 0.55, 0.98, 0.4, 0.7, 0.98, 0.34, 0.86, 0.9, 0.46, 0.92, 0.7, 0.76, 0.96, 0.45],
    body: bodyFrom([0.6, 0.94, 0.58], [0.4, 0.78, 0.94], [0.62, 0.56, 0.96]),
    eyeWide: 1.05,
    eyeTall: 1.14,
    eyeTilt: -13,
    eyeSize: 1.1,
    uneven: 0.32,
    headTall: 1.04,
    shoulders: 0.97,
    sag: -8e-3,
    lift: 0.01,
    nod: 0.03,
    roll: 0.24,
    lean: 0.04,
    pop: 0.5,
    // Quick narrow waves, each from a new side. The colours run sideways.
    fur: 0.9,
    furPace: 1.1,
    furFine: 0.9,
    furOften: 0.7,
    furLength: 0.35,
    flowX: 1.6,
    flowY: 0.3,
    swirl: 0.3
  }),
  // Greyed mauve and sage. The brows pinch, the eyes dart between two places and the shoulders give a little.
  unsure: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [0.74, 0.73, 0.8, 0.69, 0.66, 0.82, 0.66, 0.7, 0.78, 0.68, 0.77, 0.71, 0.74, 0.81, 0.64, 0.82, 0.83, 0.6],
    body: bodyFrom([0.76, 0.8, 0.64], [0.68, 0.7, 0.8], [0.64, 0.66, 0.84]),
    eyeTall: 0.96,
    eyeTilt: -21,
    uneven: 0.12,
    lidTop: 0.7,
    lidTopLean: -0.3,
    headWide: 0.98,
    headTall: 0.98,
    chin: 0.1,
    shoulders: 0.94,
    sag: 0.02,
    lift: -0.01,
    nod: 0.03,
    roll: -0.09,
    lean: -0.02,
    dart: 1,
    pop: -0.3,
    // Short choppy ripples that change side each time. The colours swirl one way and back.
    fur: 0.8,
    furPace: 0.9,
    furRag: 3,
    furFine: 0.9,
    furOften: 0.9,
    furLength: 0.22,
    flowX: -0.6,
    flowY: 0.2,
    swirl: 0.9
  }),
  // Hot pink to bright yellow. The lower lids cut the eyes off flat near their middle, the cheeks widen and it bounces.
  delighted: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [1, 0.56, 0.76, 1, 0.45, 0.6, 1, 0.5, 0.4, 1, 0.66, 0.25, 1, 0.83, 0.2, 1, 0.95, 0.36],
    body: bodyFrom([1, 0.86, 0.26], [1, 0.58, 0.36], [1, 0.48, 0.66]),
    eyeWide: 1.25,
    eyeTall: 1.1,
    eyeTilt: -25,
    eyeSize: 1.28,
    lidBottom: 0.05,
    lidBottomLean: 0.3,
    headWide: 1.1,
    headTall: 1.02,
    chin: 0.4,
    shoulders: 1.04,
    sag: -0.03,
    lift: 0.02,
    nod: -0.04,
    lean: 0.05,
    bounce: 1,
    pop: 1,
    // Tall quick waves running up. The colours swirl fast.
    fur: 1.2,
    furPace: 1.4,
    furRag: 1.2,
    furFine: 1.1,
    furOften: 1,
    furLength: 0.7,
    furUp: 1,
    flowX: 0.8,
    flowY: 1.4,
    swirl: 1.2
  }),
  // Blanched: near white through ice blue to pale yellow. Everything pulls up and narrow, and the eyes go huge and round.
  startled: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [0.96, 0.98, 1, 0.8, 0.93, 1, 0.7, 0.9, 0.98, 0.8, 0.95, 0.86, 0.95, 0.97, 0.7, 1, 0.95, 0.56],
    body: bodyFrom([0.96, 0.96, 0.7], [0.76, 0.92, 0.96], [0.86, 0.9, 1]),
    eyeWide: 1.08,
    eyeTall: 1.24,
    eyeTilt: -25,
    eyeSize: 1.5,
    headWide: 0.93,
    headTall: 1.15,
    shoulders: 0.9,
    sag: -0.05,
    lift: 0.03,
    nod: -0.06,
    lean: -0.03,
    // Short fine spikes standing straight up, like hair on end.
    sprout: 1,
    sproutSpread: 0.2,
    sproutTall: 0.07,
    sproutFat: 0.024,
    sproutBeat: 26,
    pop: 1.6,
    // Every wave shoots up from the base, and the crown's spikes jerk about.
    sproutJolt: 1,
    fur: 1.7,
    furPace: 2.6,
    furRag: 2.6,
    furFine: 0.8,
    furOften: 1,
    furLength: 0.3,
    furUp: 1,
    flowX: 0,
    flowY: 3,
    swirl: 0.2
  }),
  // Red, with the heat at the top. The head squashes wide and drops between hunched shoulders, the lids
  // slant down to the middle, big spikes stand on the crown and it trembles.
  angry: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [1, 0.8, 0.26, 1, 0.5, 0.15, 0.98, 0.28, 0.12, 0.9, 0.14, 0.14, 0.79, 0.08, 0.2, 0.62, 0.05, 0.22],
    body: bodyFrom([0.8, 0.1, 0.16], [0.93, 0.24, 0.12], [0.6, 0.06, 0.24]),
    eyeWide: 1.15,
    eyeTall: 1.05,
    eyeTilt: -25,
    eyeSize: 1.3,
    lidTop: 0.42,
    lidTopLean: 0.42,
    lidBottom: 2,
    headWide: 1.14,
    headTall: 0.94,
    chin: 0.55,
    shoulders: 1.06,
    sag: -0.045,
    lift: -0.02,
    nod: 0.1,
    lean: 0.05,
    tremble: 0.5,
    pop: -1,
    // Sudden waves come up from the base and end in a row of big pointed spikes
    // that stand straight up from the crown. Cross more than fierce. The colours rush upwards like heat.
    sprout: 1,
    sproutSpread: 0.8,
    sproutTall: 0.03,
    sproutFat: 9e-3,
    sproutCount: 13,
    sproutBud: 0,
    sproutBeat: 9,
    sproutUp: 1,
    fur: 1.8,
    furPace: 2.2,
    furRag: 1.6,
    furFine: 1.5,
    furOften: 1,
    furLength: 0.5,
    furUp: 1,
    flowX: 0,
    flowY: 2.4,
    swirl: 0.15,
    // Red a third of the way round the wheel is orange or pink. Angry takes a small share of an activity's turn and stays red.
    hueTake: 0.38
  }),
  // Slate and dull blue. The head sinks and tips, the shoulders slide down and narrow, the lids hang at the outer corners.
  deflated: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [0.5, 0.56, 0.7, 0.46, 0.52, 0.68, 0.42, 0.5, 0.66, 0.42, 0.52, 0.62, 0.46, 0.56, 0.6, 0.52, 0.6, 0.6],
    body: bodyFrom([0.5, 0.58, 0.6], [0.44, 0.5, 0.64], [0.4, 0.44, 0.6]),
    eyeWide: 1.1,
    eyeTall: 0.8,
    eyeTilt: 5,
    eyeSize: 0.95,
    lidTop: 0.3,
    lidTopLean: -0.4,
    gazeY: -0.9,
    headWide: 0.97,
    headTall: 0.94,
    chin: 0.5,
    shoulders: 0.88,
    sag: 0.06,
    lift: -0.045,
    nod: 0.2,
    roll: 0.1,
    lean: -0.04,
    // Drops hanging off the jaw.
    sproutCount: 3,
    sprout: 1,
    sproutAt: 3.1416,
    sproutSpread: 0.34,
    sproutTall: 8e-3,
    sproutFat: 0.012,
    sproutBud: 0.016,
    sproutBeat: 1.3,
    pop: -0.8,
    // Hardly any spikes, in slow waves that run downwards. The colours sink.
    fur: 0.25,
    furPace: 0.3,
    furRag: 0.5,
    furFine: 1.3,
    furOften: 0.1,
    furLength: 0.8,
    furUp: -1,
    flowX: 0,
    flowY: -0.5,
    swirl: 0
  }),
  // Soft greens, sea green at the crown and pale spring green at the chin. Small round eyes look up from a bowed head, and the shoulders give a little.
  docile: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [0.3, 0.68, 0.52, 0.36, 0.74, 0.54, 0.45, 0.8, 0.56, 0.56, 0.86, 0.6, 0.68, 0.9, 0.66, 0.8, 0.95, 0.74],
    body: bodyFrom([0.72, 0.92, 0.68], [0.44, 0.78, 0.58], [0.34, 0.66, 0.56]),
    eyeTall: 0.84,
    eyeSize: 0.85,
    gazeY: 0.45,
    headWide: 0.99,
    headTall: 0.98,
    chin: 0.2,
    shoulders: 0.95,
    sag: 0.018,
    lift: -0.012,
    nod: 0.12,
    lean: -0.03,
    pop: -0.3,
    // Low, long waves at a slow pace from any side. The colours hardly move.
    fur: 0.35,
    furPace: 0.35,
    furRag: 0.4,
    furFine: 1.1,
    furOften: 0.4,
    furLength: 1.1,
    flowX: 0.15,
    flowY: 0.3,
    swirl: 0.1
  }),
  // Purple, deep at the crown and lilac at the chin. The head tips back and a level upper lid shuts the top half of each eye.
  disdainful: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [0.36, 0.22, 0.58, 0.44, 0.23, 0.6, 0.53, 0.25, 0.62, 0.62, 0.3, 0.64, 0.7, 0.4, 0.7, 0.78, 0.54, 0.8],
    body: bodyFrom([0.72, 0.46, 0.74], [0.5, 0.26, 0.62], [0.36, 0.22, 0.52]),
    eyeWide: 1.2,
    // The outer corners are lowered a little, so the level lid reads as a look down the nose on the heads whose eyes take a share of a feeling's tilt.
    eyeTilt: -15,
    eyeSize: 1.05,
    lidTop: 0.15,
    gazeY: -0.3,
    headTall: 1.02,
    chin: 0.1,
    shoulders: 1.03,
    lift: 0.012,
    nod: -0.1,
    lean: -0.02,
    pop: 0.3,
    // Slow waves with a clean front roll down from the crown, far apart. The colours slide down.
    fur: 0.6,
    furPace: 0.35,
    furRag: 0.3,
    furFine: 1.2,
    furOften: 0.2,
    furLength: 0.5,
    furUp: -1,
    flowX: 0,
    flowY: -0.25,
    swirl: 0.05
  }),
  // Wheat, deeper at the crown and pale at the chin. Round open eyes, the head as it is drawn, even waves.
  neutral: __spreadProps(__spreadValues(__spreadValues({}, EYES_OPEN), AT_REST), {
    ramp: [0.72, 0.64, 0.46, 0.76, 0.68, 0.5, 0.8, 0.73, 0.54, 0.84, 0.78, 0.59, 0.88, 0.83, 0.65, 0.92, 0.88, 0.72],
    body: bodyFrom([0.9, 0.85, 0.66], [0.82, 0.75, 0.56], [0.74, 0.66, 0.5]),
    // A little wider than the head's own eye.
    eyeWide: 1.19,
    eyeSize: 1.05,
    // Low waves at an even pace from any side.
    fur: 0.5,
    furPace: 0.7,
    furRag: 0.8,
    furOften: 0.6,
    furLength: 0.6,
    flowX: 0.4,
    flowY: 0.4,
    swirl: 0.15,
    // Wheat holds little colour, and a turn shows less on it. Neutral takes more of an activity's turn.
    hueTake: 1.4
  })
};
function copyFeeling(from) {
  return __spreadProps(__spreadValues({}, from), { ramp: [...from.ramp], body: [...from.body] });
}
function copyInto(from, out) {
  for (const key of Object.keys(from)) {
    const value = from[key];
    if (typeof value === "number") out[key] = value;
    else {
      const list = out[key];
      for (let i = 0; i < value.length; i++) list[i] = value[i];
    }
  }
  return out;
}
var NUMBERS = Object.keys(FEELINGS.calm).filter((key) => key !== "ramp" && key !== "body");
function layInto(from, out) {
  for (let i = 0; i < NUMBERS.length; i++) out[NUMBERS[i]] = from[NUMBERS[i]];
  out.ramp = from.ramp;
  out.body = from.body;
  return out;
}
var ARRIVED = 1e-5;
var LOOSE = /* @__PURE__ */ new Set(["headWide", "headTall", "shoulders", "chin", "sag", "lift", "nod", "roll", "lean", "eyeWide", "eyeTall", "eyeTilt", "eyeSize", "uneven", "lidTop", "lidTopLean", "lidBottom", "lidBottomLean"]);
var SPEEDS = /* @__PURE__ */ new WeakMap();
var KEYS_CACHE = /* @__PURE__ */ new WeakMap();
var SPRUNG_OUT = [0, 0];
var COLOURS = ["ramp", "body"];
var EYES = /* @__PURE__ */ new Set(["eyeWide", "eyeTall", "eyeTilt", "eyeSize", "uneven", "lidTop", "lidTopLean", "lidBottom", "lidBottomLean", "gazeX", "gazeY"]);
var COLOUR_SPEEDS = /* @__PURE__ */ new WeakMap();
var EASED = {
  /** A spring that does not run past is within a twentieth of its place this many of its own time units after it sets off. */
  settle: 4.74,
  /** How many times as fast the eyes, the shapes and the colours go as the rest. */
  eyes: 1.5,
  shapes: 1.15,
  colours: 0.8,
  /** Under 1. The shapes run past by about a twentieth and come back. */
  shapeDamping: 0.7,
  /** The seconds a change takes when the call does not say, and the shortest and longest a call may ask for. */
  over: 0.7,
  least: 0.2,
  most: 2
};
function sprung(value, speed, target, w, damping, dt, steps) {
  const step = dt / steps;
  const ww = w * w * step;
  const damp = 1 / (1 + 2 * damping * w * step);
  for (let i = 0; i < steps; i++) {
    speed = (speed + ww * (target - value)) * damp;
    value += speed * step;
  }
  SPRUNG_OUT[0] = value;
  SPRUNG_OUT[1] = speed;
  return SPRUNG_OUT;
}
function easeNumbers(now, to, dt, over) {
  var _a;
  if (dt <= 0) return;
  const base = EASED.settle / Math.max(0.05, over);
  let speeds = SPEEDS.get(now);
  if (!speeds) SPEEDS.set(now, speeds = {});
  const steps = Math.max(1, Math.ceil(dt * 240));
  let keys = KEYS_CACHE.get(to);
  if (!keys) {
    keys = [];
    for (const key of Object.keys(to)) {
      if (typeof to[key] === "number") keys.push(key);
    }
    KEYS_CACHE.set(to, keys);
  }
  for (let k = 0; k < keys.length; k++) {
    const key = keys[k];
    const target = to[key];
    const current = now[key];
    if (current === void 0 || current === target && !speeds[key]) continue;
    const isEye = EYES.has(key);
    const shape = !isEye && LOOSE.has(key);
    const w = base * (isEye ? EASED.eyes : shape ? EASED.shapes : 1);
    const next = sprung(current, (_a = speeds[key]) != null ? _a : 0, target, w, shape ? EASED.shapeDamping : 1, dt, steps);
    const value = next[0];
    const speed = next[1];
    const there = Math.abs(target - value) < ARRIVED && Math.abs(speed) < 10 * ARRIVED;
    now[key] = there ? target : value;
    speeds[key] = there ? 0 : speed;
  }
}
function feelEased(now, to, dt, over) {
  var _a;
  if (dt <= 0) return;
  easeNumbers(now, to, dt, over);
  const base = EASED.settle / Math.max(0.05, over);
  const steps = Math.max(1, Math.ceil(dt * 240));
  let colours = COLOUR_SPEEDS.get(now);
  if (!colours) COLOUR_SPEEDS.set(now, colours = { ramp: [], body: [] });
  for (const key of COLOURS) {
    const list = now[key];
    const target = to[key];
    for (let i = 0; i < target.length; i++) {
      if (list[i] === target[i] && !colours[key][i]) continue;
      const next = sprung(list[i], (_a = colours[key][i]) != null ? _a : 0, target[i], base * EASED.colours, 1, dt, steps);
      const value = next[0];
      const speed = next[1];
      const there = Math.abs(target[i] - value) < ARRIVED && Math.abs(speed) < 10 * ARRIVED;
      list[i] = there ? target[i] : value;
      colours[key][i] = there ? 0 : speed;
    }
  }
}
function settleFeeling(now, to) {
  copyInto(to, now);
  SPEEDS.delete(now);
  COLOUR_SPEEDS.delete(now);
}
function settleNumbers(now, to) {
  Object.assign(now, to);
  SPEEDS.delete(now);
}
function drifting(colours, clock, swing, out, turn = 0) {
  for (let i = 0; i < colours.length; i += 3) {
    const n = i / 3;
    const angle = turn + swing * (Math.sin(clock * 0.47 + n * 1.3) + 0.6 * Math.sin(clock * 0.83 + n * 2.9));
    const r = colours[i];
    const g = colours[i + 1];
    const b = colours[i + 2];
    const y = 0.299 * r + 0.587 * g + 0.114 * b;
    const p = 0.596 * r - 0.274 * g - 0.322 * b;
    const q = 0.211 * r - 0.523 * g + 0.312 * b;
    const cos = Math.cos(angle * Math.PI / 180);
    const sin = Math.sin(angle * Math.PI / 180);
    const p2 = cos * p - sin * q;
    const q2 = sin * p + cos * q;
    out[i] = Math.min(1, Math.max(0, y + 0.956 * p2 + 0.621 * q2));
    out[i + 1] = Math.min(1, Math.max(0, y - 0.272 * p2 - 0.647 * q2));
    out[i + 2] = Math.min(1, Math.max(0, y - 1.106 * p2 + 1.703 * q2));
  }
  return out;
}

// src/core/accents.ts
var ACCENT_NAMES = ["up-nod", "hard-nod", "soft-nod", "small-beat", "eye-lead", "body-lift", "reverse", "gap", "hold", "take", "shake", "tilt", "look-away", "glance", "lean-in"];
var LISTENING_ACCENTS = ["soft-nod", "tilt", "shake", "glance"];
function canAccent(activity, kind) {
  return activity === "speaking" || activity === "listening" && kind !== void 0 && LISTENING_ACCENTS.includes(kind);
}
var CHANNELS = ["nod", "lift", "roll", "turn", "gazeX", "gazeY", "wide", "squint", "sag", "lean", "sway", "pause", "push"];
var SIDEWAYS = /* @__PURE__ */ new Set(["roll", "turn", "gazeX", "sway"]);
var PART = { nod: "head", lift: "head", roll: "head", turn: "head", gazeX: "eyes", gazeY: "eyes", wide: "eyes", squint: "eyes", sag: "body", lean: "body", sway: "body", pause: null, push: null };
var ACCENT_FULL = {
  /** Radians the head tips forward. */
  nod: 0.065,
  /** Units the head rises. */
  lift: 0.01,
  /** Radians the head rolls to its left. */
  roll: 0.05,
  /** How far the head turns to the side, as a share of its full turn towards the pointer. */
  turn: 0.3,
  /** How far the eyes slide across and up, as a share of their reach. */
  gazeX: 1,
  gazeY: 1,
  /** How wide the eyes open. 1 is the take's wide eyes. */
  wide: 1,
  /** How far the eyes widen with a stroke up, or narrow with a stroke down when it is below 0. */
  squint: 1,
  /** Units the shoulders drop. Below 0 they rise. */
  sag: 0.014,
  /** How far the figure comes forward, as extra size. */
  lean: 0.012,
  /** Units the shoulders shift sideways. */
  sway: 0.012,
  /** The share of its own motion the figure stops. */
  pause: 1,
  /** The push on the colours' flow. */
  push: 1
};
var ACCENT = {
  /** The frames a second the moments are written in. */
  fps: 24,
  /** How fast a number goes to its place where a moment does not say, in cycles a second. It arrives without running past. */
  hz: 4.5,
  /** How fast a number goes back to rest. */
  settle: 2.2,
  /** The fastest any number goes, once the feeling has sped it up. */
  fastest: 20,
  /** Size by feeling: the share added at arousal 1, and the share added at arousal -1 with pleasure -1. See `accentFeel`. */
  sizeHigh: 0.8,
  sizeSad: 0.4,
  /** Speed by feeling: the share added at arousal 1, and the share the accent's length grows by at arousal -1. */
  fasterHigh: 1,
  slowerLow: 0.4,
  /** A firing's size and its length each vary by up to this share either way. */
  sizeSpread: 0.12,
  lengthSpread: 0.1,
  /** Wide eyes at 1: the shares added to the eyes' size and height, and how far both lids draw back, in eye radii. */
  wideSize: 0.2,
  wideTall: 0.08,
  wideLids: 0.5,
  /**
   * The eyes' part in a stroke: a slight widening on the way up and a slight narrowing on the way down. `squint` is how far they
   * go for a stroke of full size. At 1 they are `squintTall` taller and `squintSize` larger. They set off `squintAhead` seconds
   * before the head's stroke. A change of expression in the middle of a move goes unseen (Johnston note 8, Lasseter 1987), and a
   * brow raise leads an accent by 60 ms (Flecha-Garcia 2010). They go back `squintHold` frames after the main beat.
   */
  squint: 0.5,
  squintTall: 0.12,
  squintSize: 0.06,
  squintAhead: 0.06,
  squintHold: 2,
  squintHz: 5,
  /** Above 1. The eyes creep on towards their place until they are sent back, and are at their most after the head's low point. */
  squintDamping: 1.25,
  squintBack: 3,
  /** A blink that follows an accent comes this many frames after its main beat, as the head settles. */
  blinkAfter: 6,
  /** How many times its speed is added to the colours' flow at the top of a push, how fast the push comes and how fast it eases back. */
  flowPush: 3,
  pushHz: 7,
  pushBack: 1.8,
  /** How many frames a push lasts before it eases back. */
  pushFrames: 3,
  /**
   * The most an accent adds to the eyes, however large its size and the feeling make it: how far they slide, as a share of their reach,
   * and how wide they open. Up to the first number of each pair nothing is taken off. Past it the rest is eased in under the second.
   */
  gazeMost: [1.2, 2],
  wideMost: [1, 1.6],
  squintMost: [1, 1.5],
  /** The most an accent turns the head, as a share of its full turn. */
  turnMost: [0.6, 1],
  /** With nothing left to do and closer to rest than this share of its full size, a number is put at rest. */
  rest: 1e-4,
  /** The springs are stepped this many seconds at a time. */
  step: 1 / 240
};
var FOLLOW = {
  /** The trailing spring: how fast it rings and how soon it settles. Under 1 it runs past rest and comes back. */
  hz: 2,
  damping: 0.5,
  /** The travel down is these shares of the nod, the lift (upwards) and the shoulders' drop, each as a share of its full size. */
  nod: 0.5,
  lift: 0.5,
  sag: 0.25,
  /** The travel across is these shares of the roll, the turn and the shoulders' shift. */
  roll: 0.5,
  turn: 0.5,
  sway: 0.5,
  /** Colours: how far the colour field slides at a trail of 1, in the units the colours' travel is counted in, and the share of that the swirl turns by. */
  colour: 0.12,
  swirl: 0.6,
  /** The most the colour field slides. Nothing is taken off below the first number. In the shaders 0.5 is 1.5 radians of a ripple of colour. */
  colourMost: [0.25, 0.5],
  /** Spikes: the share taller they stand at a swell of 1. The swell is a second spring that chases how far the head is from rest, whichever way. */
  fur: 0.2,
  /** The most the spikes grow, and the most they shrink when the swell runs past rest. Twice as tall at most, half as tall at least. */
  furMost: [0.5, 1],
  furLeast: [0.25, 0.5],
  /** Spikes: how far the waves' fronts slide at a trail of 1, in ball radii. The spikes that are up move with them. */
  front: 0.08,
  frontMost: [0.2, 0.35],
  /** With the head at rest and the trail closer to rest than this, the trail is put at rest. */
  rest: 1e-4
};
var VOICE = {
  /** How fast the spikes and colours follow the loudness, the head follows it, and the phrase's pose comes and goes, in cycles a second. */
  hz: 6,
  headHz: 2.2,
  /** Under 1. The head runs a little past its place as a word ends and comes back. */
  headDamping: 0.6,
  phraseHz: 0.9,
  /** With no sound for this many seconds a phrase has ended, and the next one tips the other way. */
  breath: 0.5,
  /** Each syllable at full loudness: the share taller the fine spikes stand, and how many times its speed is added to the colours' flow. */
  fur: 0.14,
  push: 0.7,
  /** Each word at full loudness: radians the head dips and units it drops. */
  nod: 0.012,
  drop: 15e-4,
  /** Each phrase: units the head rises and the shoulders rise, the extra size the figure comes forward by, and radians the head tips. */
  rise: 4e-3,
  shoulders: 4e-3,
  lean: 6e-3,
  roll: 0.02,
  /** A voice with no words: syllables a second, and the seconds each phrase lasts and the seconds of breath after it, in turn. For speaking with no loudness passed in. */
  babble: { syllables: 4.6, phrases: [2.3, 1.4, 3.1], breaths: [0.6, 0.55, 0.8] }
};
var BACK = 2.6;
var SOFT = ACCENT.settle;
var ACCENTS = {
  // The eyes go up. The head dips a little for four frames, then rises, and the shoulders follow it.
  "up-nod": {
    evokes: "Lift, openness, a bright or asking tone.",
    why: "Richard Williams's up accent. Graf 2002 found a small dip then a rise at the start of most sentences (one speaker). The asking tone is an inference.",
    when: "The first stress of a sentence. Questions.",
    lag: { eyes: 0, head: 2, body: 4 },
    stroke: { at: 4, way: -1 },
    beat: 8.5,
    weight: 2,
    rest: 1,
    moves: {
      gazeY: [{ at: 0, to: 0.5 }, { at: 11, to: 0 }],
      nod: [{ at: 0, to: 0.35, hz: 3 }, { at: 4, to: -1 }, { at: 8.5, to: 0, hz: BACK }],
      lift: [{ at: 0, to: -0.3, hz: 3 }, { at: 4, to: 1 }, { at: 8.5, to: 0, hz: BACK }],
      // The head tips to one side as it rises.
      roll: [{ at: 4, to: 0.35 }, { at: 8.5, to: 0, hz: BACK }],
      sag: [{ at: 4, to: -0.4 }, { at: 8.5, to: 0, hz: SOFT }]
    }
  },
  // The head lifts a little for four frames, drops past its place and comes back. The only accent that runs past.
  "hard-nod": {
    evokes: "Force and certainty.",
    why: "Williams's hard accent. Kelly: the biggest move of a line lands on its operative word.",
    when: "Once a line at most, on the word that matters most. High-arousal lines.",
    lag: { eyes: 0, head: 2, body: 3 },
    stroke: { at: 4, way: 1 },
    beat: 8,
    weight: 1.5,
    rest: 1,
    blink: 0.5,
    moves: {
      gazeY: [{ at: 0, to: -0.5 }, { at: 10, to: 0 }],
      nod: [{ at: 0, to: -0.15, hz: 3 }, { at: 4, to: 1, hz: 3.4, damping: 0.5 }, { at: 9, to: 0, hz: 3 }],
      lift: [{ at: 0, to: 0.15, hz: 3 }, { at: 4, to: -0.8, hz: 3.4, damping: 0.5 }, { at: 9, to: 0, hz: 3 }],
      sag: [{ at: 4, to: 0.5 }, { at: 9, to: 0, hz: SOFT }]
    }
  },
  // The head eases down at the slow end of a nod's timing and carries on back. The next one eases up.
  "soft-nod": {
    evokes: "Gentleness, agreement, thought.",
    why: "Williams's soft accent. Thomas and Johnston: the same head move played slowly reads as thoughtful.",
    when: "Mid-phrase, where the line keeps flowing. Calm, warm and deflated lines.",
    lag: { eyes: 0, head: 3, body: 5 },
    stroke: { at: 4, way: 1 },
    beat: 9.15,
    turns: true,
    weight: 2,
    rest: 1,
    moves: {
      gazeY: [{ at: 0, to: -0.3, hz: 3 }, { at: 12, to: 0, hz: 1.5 }],
      nod: [{ at: 0, to: -0.1, hz: 2.5 }, { at: 4, to: 0.7, hz: 3.2 }, { at: 9.1, to: 0, hz: 2.5 }],
      lift: [{ at: 0, to: 0.1, hz: 2.5 }, { at: 4, to: -0.5, hz: 3.2 }, { at: 9.1, to: 0, hz: 2.5 }],
      // It tips and turns a little to one side with the nod.
      roll: [{ at: 4, to: 0.4, hz: 3.2 }, { at: 9.1, to: 0, hz: 2.5 }],
      turn: [{ at: 4, to: 0.25, hz: 3.2 }, { at: 9.1, to: 0, hz: 2.5 }],
      sag: [{ at: 4, to: 0.3, hz: 2 }, { at: 9.1, to: 0, hz: 1.6 }]
    }
  },
  // A nod at two fifths of full size with no preparation, over in about 300 ms. The head alone.
  "small-beat": {
    evokes: "Rhythm, keeping time, no emphasis.",
    why: "Kelly: lesser stresses get a small head move. Graf 2002: about 40% of accents carry a clear nod.",
    when: "The other stressed words in a line.",
    lag: { eyes: 0, head: 1.5, body: 3 },
    stroke: { at: 0, way: 1 },
    beat: 3,
    weight: 3,
    rest: 1,
    moves: {
      nod: [{ at: 0, to: 0.4, hz: 5 }, { at: 3, to: 0, hz: 3.6 }],
      lift: [{ at: 0, to: -0.3, hz: 5 }, { at: 3, to: 0, hz: 3.6 }],
      // Each beat goes a little to the other side from the last.
      turn: [{ at: 0, to: 0.3, hz: 5 }, { at: 3, to: 0, hz: 3.6 }]
    }
  },
  // The eyes drop three frames before the head nods after them. The eyes' move is the nod's preparation.
  "eye-lead": {
    evokes: "Thought. It decided before it moved.",
    why: "Lasseter 1994: lead with the eyes. The Disney gaze robot.",
    when: "The start of a line or a change of thought.",
    lag: { eyes: 0, head: 3, body: 5 },
    stroke: { at: 0, way: 1 },
    beat: 4.5,
    weight: 1.5,
    rest: 1,
    moves: {
      gazeY: [{ at: 0, to: -1 }, { at: 9, to: 0, hz: 3 }],
      // The eyes go down and to one side, and the head turns after them.
      gazeX: [{ at: 0, to: 0.5 }, { at: 9, to: 0, hz: 3 }],
      turn: [{ at: 0, to: 0.45 }, { at: 4.5, to: 0, hz: BACK }],
      nod: [{ at: 0, to: 0.7 }, { at: 4.5, to: 0, hz: BACK }],
      lift: [{ at: 0, to: -0.5 }, { at: 4.5, to: 0, hz: BACK }],
      sag: [{ at: 0, to: 0.3 }, { at: 4.5, to: 0, hz: SOFT }]
    }
  },
  // The shoulders rise and the figure comes forward four frames before the head lifts.
  "body-lift": {
    evokes: "A breath in, energy gathering.",
    why: "Johnston note 7: the body lifts four frames before the word. Takayama 2011: showing forethought raised readability and appeal.",
    when: "Just before the main word of an excited line.",
    lag: { body: 0, eyes: 2, head: 4 },
    stroke: { at: 0, way: -1 },
    beat: 5,
    weight: 1.5,
    rest: 1,
    moves: {
      sag: [{ at: 0, to: -1 }, { at: 9, to: 0, hz: SOFT }],
      lean: [{ at: 0, to: 1 }, { at: 9, to: 0, hz: SOFT }],
      gazeY: [{ at: 0, to: 0.4 }, { at: 7, to: 0 }],
      nod: [{ at: 0, to: -0.6 }, { at: 5, to: 0, hz: SOFT }],
      lift: [{ at: 0, to: 0.8 }, { at: 5, to: 0, hz: SOFT }]
    }
  },
  // The shoulders and the head lean a little one way, flip to the other and ease back. The next one starts from the other side.
  reverse: {
    evokes: "A change of mind or attitude.",
    why: "Larson and Kelly: the strongest tool for a big emotional turn.",
    when: "The turn in a line. Once in a passage.",
    lag: { body: 0, eyes: 1, head: 3 },
    stroke: { at: 5, way: 0 },
    beat: 8.5,
    weight: 0.7,
    rest: 3,
    blink: 0.4,
    moves: {
      sway: [{ at: 0, to: -0.5 }, { at: 5, to: 1 }, { at: 24, to: 0, hz: 1 }],
      gazeX: [{ at: 0, to: -0.3 }, { at: 5, to: 0.6 }, { at: 14, to: 0, hz: 2 }],
      roll: [{ at: 0, to: -0.5 }, { at: 5, to: 1 }, { at: 24, to: 0, hz: 1 }],
      turn: [{ at: 0, to: -0.4 }, { at: 5, to: 0.8 }, { at: 24, to: 0, hz: 1 }]
    }
  },
  // The figure's own motion stops for a quarter of a second. On the release the eyes, the head and the shoulders lift a little, one after another.
  gap: {
    evokes: "Suspense, weight on the next word.",
    why: "Kelly: a pause just before the climax.",
    when: "Right before the single most important word.",
    lag: { eyes: 5, head: 7, body: 9 },
    stroke: { at: 0, way: -1 },
    beat: 4,
    weight: 1,
    rest: 2,
    moves: {
      pause: [{ at: 0, to: 1, hz: 8 }, { at: 6, to: 0, hz: 5 }],
      gazeY: [{ at: 0, to: 0.3 }, { at: 5, to: 0 }],
      nod: [{ at: 0, to: -0.35 }, { at: 4, to: 0, hz: SOFT }],
      lift: [{ at: 0, to: 0.4 }, { at: 4, to: 0, hz: SOFT }],
      sag: [{ at: 0, to: -0.25 }, { at: 4, to: 0, hz: SOFT }]
    }
  },
  // Accents stop for a beat. Most of the figure's own motion stops with them and a slow drift is left.
  hold: {
    evokes: "Sincerity. It lets the line land.",
    why: "Kelly on pause. Lasseter 1994: a full stop looks dead, so one part keeps drifting.",
    when: "After the line that matters most.",
    lag: { eyes: 0, head: 0, body: 0 },
    stroke: null,
    beat: null,
    weight: 0.6,
    rest: 3,
    moves: {
      pause: [{ at: 0, to: 0.85, hz: 3 }, { at: 20, to: 0, hz: 1.5 }]
    }
  },
  // A dip, a snap up to wide eyes held for about two frames, then a settle.
  take: {
    evokes: "Surprise.",
    why: "A. Williams 2020: dip, snap to a wide extreme for two frames, settle.",
    when: "A reaction to something unexpected. Rare.",
    lag: { eyes: 0, head: 2, body: 4 },
    stroke: { at: 4, way: -1 },
    beat: 8,
    weight: 0.4,
    rest: 3,
    blink: 0.6,
    moves: {
      gazeY: [{ at: 0, to: -0.5 }, { at: 5, to: 0.4 }, { at: 10, to: 0 }],
      wide: [{ at: 7, to: 1, hz: 8 }, { at: 11, to: 0, hz: 2.5 }],
      nod: [{ at: 0, to: 0.8 }, { at: 4, to: -1, hz: 8 }, { at: 8, to: 0, hz: 2 }],
      lift: [{ at: 0, to: -0.7 }, { at: 4, to: 1.2, hz: 8 }, { at: 8, to: 0, hz: 2 }],
      sag: [{ at: 0, to: 0.6 }, { at: 3, to: -0.8, hz: 8 }, { at: 7, to: 0, hz: SOFT }]
    }
  },
  // The gestures: moves with a meaning of their own, mostly sideways. A developer, or the model writing the line, asks for one by name.
  // The head turns one way, the other, part of the way back and home. The eyes stay on the viewer.
  shake: {
    evokes: "No. Also very, or not sure.",
    why: "McClave 2000: speakers' head movements carry meaning, with patterns for intensification and for uncertain statements (abstract read). Kendon 2002 on the head shake, not read.",
    when: "On the word that refuses or denies. On an intensifier.",
    lag: { eyes: 0, head: 0, body: 2 },
    stroke: { at: 0, way: 0 },
    beat: 2.5,
    weight: 0.8,
    rest: 2,
    moves: {
      turn: [{ at: 0, to: 0.7, hz: 6 }, { at: 2.5, to: -0.7, hz: 6 }, { at: 5.5, to: 0.4, hz: 6 }, { at: 8.5, to: 0, hz: 3 }],
      gazeX: [{ at: 0, to: -0.25, hz: 6 }, { at: 2.5, to: 0.25, hz: 6 }, { at: 5.5, to: -0.15, hz: 6 }, { at: 8.5, to: 0, hz: 3 }],
      sway: [{ at: 0, to: -0.2, hz: 4 }, { at: 2.5, to: 0.2, hz: 4 }, { at: 8.5, to: 0, hz: SOFT }]
    }
  },
  // The head tips to one side and lifts a little, stays there for about a third of a second and eases back. The shoulders shift the other way.
  tilt: {
    evokes: "A question, doubt, or fondness.",
    why: "Head tilts are reported to convey interest, uncertainty and questioning (a 2025 review of conversational head gestures, arXiv 2512.03636, snippet read). McClave 2000 links head movement to uncertain statements.",
    when: "A question. A line it is not sure of. A fond line.",
    lag: { eyes: 0, head: 1, body: 3 },
    stroke: { at: 0, way: 0 },
    beat: 6,
    weight: 1,
    rest: 2,
    moves: {
      roll: [{ at: 0, to: 1, hz: 3 }, { at: 14, to: 0, hz: 1.6 }],
      lift: [{ at: 0, to: 0.3, hz: 3 }, { at: 14, to: 0, hz: 1.6 }],
      gazeY: [{ at: 0, to: 0.2 }, { at: 12, to: 0 }],
      sway: [{ at: 0, to: -0.35, hz: 2.5 }, { at: 14, to: 0, hz: 1.4 }]
    }
  },
  // The eyes go up and to one side, the head turns after them three frames later, and the eyes come back before the head does.
  "look-away": {
    evokes: "Thinking. Searching for the word.",
    why: "Andrist 2013: speakers look away while they think, for about 3.5 seconds, starting before they speak. Lasseter 1994: the eyes lead the head.",
    when: "Just before an answer. Mid-line, at a word it has to find.",
    lag: { eyes: 0, head: 3, body: 6 },
    stroke: { at: 0, way: 0 },
    beat: 6,
    weight: 0.8,
    rest: 3,
    moves: {
      gazeX: [{ at: 0, to: 1 }, { at: 16, to: 0, hz: 3 }],
      gazeY: [{ at: 0, to: 0.6 }, { at: 16, to: 0, hz: 3 }],
      turn: [{ at: 0, to: 0.8, hz: 2.6 }, { at: 16, to: 0, hz: 2.2 }],
      nod: [{ at: 0, to: -0.3, hz: 2.6 }, { at: 16, to: 0, hz: 2.2 }],
      roll: [{ at: 0, to: 0.3, hz: 2.6 }, { at: 16, to: 0, hz: 2 }]
    }
  },
  // The eyes dart to one side, the head turns and dips after them and the shoulders shift that way. Each one goes to the other side from the last.
  glance: {
    evokes: "This one. That one. A place for each thing it names.",
    why: "McClave, Kim, Tamer and Mileff 2007: the head takes a new position for each item of a list, in four languages (abstract read). McClave 2000: the head points to what is talked about.",
    when: "Each item of a list. Each of two alternatives. A thing on the screen.",
    lag: { eyes: 0, head: 2, body: 4 },
    stroke: { at: 0, way: 0 },
    beat: 4.5,
    weight: 1,
    rest: 0,
    moves: {
      gazeX: [{ at: 0, to: 0.8 }, { at: 9, to: 0, hz: 3 }],
      turn: [{ at: 0, to: 0.7 }, { at: 10, to: 0, hz: 2.4 }],
      nod: [{ at: 0, to: 0.25 }, { at: 4.5, to: 0, hz: BACK }],
      sway: [{ at: 0, to: 0.4, hz: 3 }, { at: 10, to: 0, hz: 1.8 }]
    }
  },
  // The chin drops a little, and two frames later the figure comes forward and its shoulders rise. It stays close for about half a second and eases back.
  "lean-in": {
    evokes: "Interest, closeness, this matters.",
    why: "Mehrabian's work on immediacy lists a forward lean as a cue of liking and interest (not read). Larson: the body commits before the word.",
    when: "The word that matters in a warm or earnest line.",
    lag: { head: 0, eyes: 1, body: 2 },
    stroke: { at: 0, way: 1 },
    beat: 6,
    weight: 0.8,
    rest: 2,
    moves: {
      // The eyes open a little wider while it is close.
      wide: [{ at: 0, to: 0.25, hz: 4 }, { at: 15, to: 0, hz: 1.6 }],
      lean: [{ at: 0, to: 1, hz: 4 }, { at: 16, to: 0, hz: 1.5 }],
      sag: [{ at: 0, to: -0.3, hz: 4 }, { at: 16, to: 0, hz: 1.5 }],
      nod: [{ at: 0, to: 0.35, hz: 4 }, { at: 16, to: 0, hz: 1.6 }],
      lift: [{ at: 0, to: -0.2, hz: 4 }, { at: 16, to: 0, hz: 1.6 }]
    }
  }
};
var follower = () => ({ value: 0, speed: 0 });
function newAccents() {
  const springs = {};
  for (const channel of CHANNELS) springs[channel] = { value: 0, speed: 0, to: 0, hz: ACCENT.settle, damping: 1, due: [] };
  const waits = {};
  for (const name of ACCENT_NAMES) waits[name] = 0;
  return {
    since: 0,
    springs,
    way: {},
    side: -1,
    waits,
    trail: { x: 0, y: 0, vx: 0, vy: 0 },
    swell: { value: 0, speed: 0 },
    ripple: null,
    blink: null,
    voice: { level: 0, amount: 0, clock: 0, quiet: VOICE.breath, side: -1, quick: follower(), head: follower(), phrase: follower(), tilt: follower() }
  };
}
function pickAccent(state, random = Math.random, among = ACCENT_NAMES) {
  const free = among.filter((name) => state.waits[name] === 0);
  let roll = random() * free.reduce((sum, name) => sum + ACCENTS[name].weight, 0);
  for (const name of free) {
    roll -= ACCENTS[name].weight;
    if (roll < 0) return name;
  }
  return free[free.length - 1];
}
function accentFeel({ pleasure, arousal }) {
  const clamp3 = (value) => Math.min(1, Math.max(-1, value));
  const high = Math.max(0, clamp3(arousal));
  const low = Math.max(0, -clamp3(arousal));
  const sad = low * Math.max(0, -clamp3(pleasure));
  return { size: 1 + ACCENT.sizeHigh * high + ACCENT.sizeSad * sad, speed: (1 + ACCENT.fasterHigh * high) / (1 + ACCENT.slowerLow * low) };
}
var played = (feel, speed = 1) => accentFeel(feel).speed * Math.min(4, Math.max(0.25, speed));
function accentPrepare(name, feel, speed = 1) {
  const accent = ACCENTS[name];
  return accent.stroke ? accent.stroke.at / played(feel, speed) / ACCENT.fps : 0;
}
function accentWindUp(name, feel, speed = 1) {
  return ACCENTS[name].lag.head / ACCENT.fps + accentPrepare(name, feel, speed);
}
function fireAccent(state, name, feel, random = Math.random, grand = 1, skip = 0, options = {}) {
  var _a, _b, _c, _d, _e, _f, _g, _h, _i;
  const asked = Math.max(0, (_a = options.size) != null ? _a : 1);
  if (!(grand > 0) || !(asked > 0)) return false;
  const accent = ACCENTS[name];
  const vary = (spread) => random ? 1 + spread * (2 * random() - 1) : 1;
  const felt = accentFeel(feel);
  const size = felt.size * asked * vary(ACCENT.sizeSpread);
  const length = vary(ACCENT.lengthSpread) / played(feel, options.speed);
  const left = skip === "preparation" ? ((_c = (_b = accent.stroke) == null ? void 0 : _b.at) != null ? _c : 0) * length / ACCENT.fps : skip;
  let side = 1;
  if (Object.keys(accent.moves).some((channel) => SIDEWAYS.has(channel))) side = state.side = (_d = options.side) != null ? _d : -state.side;
  let way = 1;
  if (accent.turns) {
    way = -((_e = state.way[name]) != null ? _e : -1);
    state.way[name] = way;
  }
  state.since = 0;
  const after = (lag, frames) => lag / ACCENT.fps + Math.max(0, frames * length / ACCENT.fps - left);
  const beat = accent.beat === null ? null : after(accent.lag.head, accent.beat);
  state.ripple = beat === null || !accent.stroke ? null : {
    from: after(accent.lag.head, accent.stroke.at),
    at: beat,
    up: -accent.stroke.way * way,
    across: accent.stroke.way === 0 ? side : 0,
    speed: 1 / length
  };
  state.blink = beat !== null && accent.blink && random && random() < accent.blink ? beat + ACCENT.blinkAfter * length / ACCENT.fps : null;
  for (const channel of CHANNELS) {
    const spring2 = state.springs[channel];
    if (channel === "squint") {
      const stroke = accent.stroke;
      const reach = stroke ? Math.abs((_h = (_g = (_f = accent.moves.nod) == null ? void 0 : _f.find((moment) => moment.at === stroke.at)) == null ? void 0 : _g.to) != null ? _h : 0) : 0;
      if (!stroke || beat === null || stroke.way === 0 || accent.moves.wide || reach === 0) {
        spring2.due = [{ time: 0, to: 0, hz: ACCENT.settle, damping: 1 }];
        continue;
      }
      spring2.due = [
        { time: Math.max(0, after(accent.lag.head, stroke.at) - ACCENT.squintAhead), to: -stroke.way * way * reach * ACCENT.squint * size * Math.sqrt(grand), hz: ACCENT.squintHz / length, damping: ACCENT.squintDamping },
        { time: after(accent.lag.head, ((_i = accent.beat) != null ? _i : 0) + ACCENT.squintHold), to: 0, hz: ACCENT.squintBack / length, damping: 1 }
      ];
      continue;
    }
    if (channel === "push") {
      const at = beat;
      spring2.due = at === null ? [{ time: 0, to: 0, hz: ACCENT.pushBack, damping: 1 }] : [{ time: at, to: size, hz: ACCENT.pushHz, damping: 1 }, { time: at + ACCENT.pushFrames * length / ACCENT.fps, to: 0, hz: ACCENT.pushBack, damping: 1 }];
      continue;
    }
    const moments = accent.moves[channel];
    if (!moments) {
      spring2.due = [{ time: 0, to: 0, hz: ACCENT.settle, damping: 1 }];
      continue;
    }
    const part = PART[channel];
    const lag = part ? accent.lag[part] : 0;
    const more = part === "eyes" ? Math.sqrt(grand) : grand;
    const scale = ACCENT_FULL[channel] * (channel === "pause" ? 1 : size * (SIDEWAYS.has(channel) ? side : way) * more);
    const played2 = moments.filter((moment, index) => index === moments.length - 1 || moments[index + 1].at * length / ACCENT.fps > left);
    spring2.due = played2.map((moment) => {
      var _a2, _b2;
      return {
        time: after(lag, moment.at),
        to: moment.to * scale,
        hz: Math.min(ACCENT.fastest, ((_a2 = moment.hz) != null ? _a2 : ACCENT.hz) / length),
        damping: (_b2 = moment.damping) != null ? _b2 : 1
      };
    });
  }
  for (const other of ACCENT_NAMES) state.waits[other] = Math.max(0, state.waits[other] - 1);
  state.waits[name] = accent.rest;
  return true;
}
function askAccent(state, waiting, name, feel, lead, options = {}, random = Math.random) {
  if (!lead || !(lead > 0)) return void fireAccent(state, name, feel, random, 1, "preparation", options);
  const whole = accentWindUp(name, feel, options.speed);
  if (lead >= whole) return void waiting.push({ name, options, wait: lead - whole });
  fireAccent(state, name, feel, random, 1, Math.min(accentPrepare(name, feel, options.speed), whole - lead), options);
}
function dueAccents(state, waiting, feel, dt, random = Math.random) {
  for (let i = 0; i < waiting.length; i++) {
    const next = waiting[i];
    next.wait -= dt;
    if (next.wait > 0) continue;
    waiting.splice(i--, 1);
    fireAccent(state, next.name, feel, random, 1, -next.wait, next.options);
  }
}
function accentRipple(state) {
  const ripple = state.ripple;
  return ripple ? { wait: ripple.at - state.since, begun: state.since >= ripple.from, up: ripple.up, across: ripple.across, speed: ripple.speed } : null;
}
function rippleDone(state) {
  state.ripple = null;
}
function accentBlink(state) {
  if (state.blink === null || state.since < state.blink) return false;
  state.blink = null;
  return true;
}
function voicing(state, level, amount) {
  state.voice.level = level === null ? null : Math.min(1, Math.max(0, level));
  state.voice.amount = Math.max(0, amount);
}
function babble(clock) {
  const { syllables, phrases, breaths } = VOICE.babble;
  let into = clock % (phrases.reduce((sum, phrase) => sum + phrase, 0) + breaths.reduce((sum, breath) => sum + breath, 0));
  let turn = 0;
  while (into >= phrases[turn] + breaths[turn]) into -= phrases[turn] + breaths[turn++];
  if (into >= phrases[turn]) return 0;
  const bump = 0.5 - 0.5 * Math.cos(2 * Math.PI * syllables * into);
  return (0.75 + 0.25 * Math.sin(1.7 * clock)) * (0.4 + 0.6 * bump);
}
function follow(spring2, to, hz, damping, step) {
  const w = 2 * Math.PI * hz;
  spring2.speed = (spring2.speed + w * w * (to - spring2.value) * step) / (1 + 2 * damping * w * step);
  spring2.value += spring2.speed * step;
}
function voiceHead(state) {
  const { head: head2, phrase, tilt } = state.voice;
  return { nod: VOICE.nod * head2.value, lift: VOICE.rise * phrase.value - VOICE.drop * head2.value, roll: VOICE.roll * tilt.value };
}
function calmAccents(state) {
  state.ripple = null;
  state.blink = null;
  state.voice.level = 0;
  for (const channel of CHANNELS) {
    const spring2 = state.springs[channel];
    if (!spring2.due.length && spring2.to === 0) continue;
    spring2.due = [];
    spring2.to = 0;
    spring2.hz = ACCENT.settle;
    spring2.damping = 1;
  }
}
function restAccents(state) {
  calmAccents(state);
  for (const channel of CHANNELS) state.springs[channel].value = state.springs[channel].speed = 0;
  state.trail.x = state.trail.y = state.trail.vx = state.trail.vy = 0;
  state.swell.value = state.swell.speed = 0;
  const voice = state.voice;
  for (const spring2 of [voice.quick, voice.head, voice.phrase, voice.tilt]) spring2.value = spring2.speed = 0;
  voice.quiet = VOICE.breath;
}
function accentTravel(state) {
  const now = state.springs;
  const voice = voiceHead(state);
  return {
    down: FOLLOW.nod * (now.nod.value + voice.nod) / ACCENT_FULL.nod - FOLLOW.lift * (now.lift.value + voice.lift) / ACCENT_FULL.lift + FOLLOW.sag * now.sag.value / ACCENT_FULL.sag,
    across: FOLLOW.roll * (now.roll.value + voice.roll) / ACCENT_FULL.roll + FOLLOW.turn * now.turn.value / ACCENT_FULL.turn + FOLLOW.sway * now.sway.value / ACCENT_FULL.sway
  };
}
function resting(state) {
  const { voice, trail, swell } = state;
  if (voice.level !== 0 || voice.quiet < VOICE.breath || trail.x || trail.y || trail.vx || trail.vy || swell.value || swell.speed) return false;
  if (voice.quick.value || voice.quick.speed || voice.head.value || voice.head.speed || voice.phrase.value || voice.phrase.speed || voice.tilt.value || voice.tilt.speed) return false;
  for (let i = 0; i < CHANNELS.length; i++) {
    const spring2 = state.springs[CHANNELS[i]];
    if (spring2.value || spring2.speed || spring2.to || spring2.due.length) return false;
  }
  return true;
}
function accenting(state, dt) {
  if (dt <= 0) return;
  if (resting(state)) {
    state.since += dt;
    state.voice.clock += dt;
    state.voice.quiet += dt;
    return;
  }
  const steps = Math.ceil(dt / ACCENT.step);
  const step = dt / steps;
  for (let i = 0; i < steps; i++) {
    state.since += step;
    for (let c = 0; c < CHANNELS.length; c++) {
      const spring2 = state.springs[CHANNELS[c]];
      if (!spring2.value && !spring2.speed && !spring2.to && !spring2.due.length) continue;
      while (spring2.due.length && spring2.due[0].time <= state.since) {
        const next = spring2.due.shift();
        spring2.to = next.to;
        spring2.hz = next.hz;
        spring2.damping = next.damping;
      }
      const w2 = 2 * Math.PI * spring2.hz;
      spring2.speed = (spring2.speed + w2 * w2 * (spring2.to - spring2.value) * step) / (1 + 2 * spring2.damping * w2 * step);
      spring2.value += spring2.speed * step;
    }
    const voice2 = state.voice;
    voice2.clock += step;
    const loud = voice2.level === null ? babble(voice2.clock) : voice2.level;
    if (loud > 0) {
      if (voice2.quiet >= VOICE.breath) voice2.side = -voice2.side;
      voice2.quiet = 0;
    } else voice2.quiet += step;
    const talking = voice2.quiet < VOICE.breath ? voice2.amount : 0;
    follow(voice2.quick, loud * voice2.amount, VOICE.hz, 1, step);
    follow(voice2.head, loud * voice2.amount, VOICE.headHz, VOICE.headDamping, step);
    follow(voice2.phrase, talking, VOICE.phraseHz, 1, step);
    follow(voice2.tilt, talking * voice2.side, VOICE.phraseHz, 1, step);
    const { down: down2, across: across2 } = accentTravel(state);
    const trail2 = state.trail;
    const w = 2 * Math.PI * FOLLOW.hz;
    trail2.vx = (trail2.vx + w * w * (across2 - trail2.x) * step) / (1 + 2 * FOLLOW.damping * w * step);
    trail2.vy = (trail2.vy + w * w * (down2 - trail2.y) * step) / (1 + 2 * FOLLOW.damping * w * step);
    trail2.x += trail2.vx * step;
    trail2.y += trail2.vy * step;
    const swell2 = state.swell;
    swell2.speed = (swell2.speed + w * w * (Math.sqrt(down2 * down2 + across2 * across2) - swell2.value) * step) / (1 + 2 * FOLLOW.damping * w * step);
    swell2.value += swell2.speed * step;
  }
  for (const channel of CHANNELS) {
    const spring2 = state.springs[channel];
    const near = ACCENT.rest * ACCENT_FULL[channel];
    if (!spring2.due.length && spring2.to === 0 && Math.abs(spring2.value) < near && Math.abs(spring2.speed) < 10 * near) spring2.value = spring2.speed = 0;
  }
  const voice = state.voice;
  if (voice.level === 0 && voice.quiet >= VOICE.breath) {
    for (const spring2 of [voice.quick, voice.head, voice.phrase, voice.tilt]) if (Math.abs(spring2.value) < ACCENT.rest && Math.abs(spring2.speed) < 10 * ACCENT.rest) spring2.value = spring2.speed = 0;
  }
  const { down, across } = accentTravel(state);
  const trail = state.trail;
  if (down === 0 && across === 0 && Math.max(Math.abs(trail.x), Math.abs(trail.y)) < FOLLOW.rest && Math.max(Math.abs(trail.vx), Math.abs(trail.vy)) < 10 * FOLLOW.rest) trail.x = trail.y = trail.vx = trail.vy = 0;
  const swell = state.swell;
  if (down === 0 && across === 0 && Math.abs(swell.value) < FOLLOW.rest && Math.abs(swell.speed) < 10 * FOLLOW.rest) swell.value = swell.speed = 0;
}
var newLayers = () => ({ flowX: 0, flowY: 0, swirl: 0, fur: 1, slideX: 0, slideY: 0 });
function accentLayers(state, out) {
  const { x, y } = state.trail;
  const far = Math.hypot(x, y);
  const kept = (each, most) => far > 0 ? held(each * far, most) / far : each;
  const colour = kept(FOLLOW.colour, FOLLOW.colourMost);
  const front = kept(FOLLOW.front, FOLLOW.frontMost);
  out.flowX = colour * x;
  out.flowY = -colour * y;
  out.swirl = FOLLOW.swirl * out.flowY;
  const swell = FOLLOW.fur * state.swell.value;
  out.fur = (1 + held(swell, swell < 0 ? FOLLOW.furLeast : FOLLOW.furMost)) * (1 + VOICE.fur * Math.max(0, state.voice.quick.value));
  out.slideX = front * x;
  out.slideY = -front * y;
  return out;
}
var accentPause = (state) => Math.min(1, Math.max(0, state.springs.pause.value));
var accentPush = (state) => ACCENT.flowPush * Math.max(0, state.springs.push.value) + VOICE.push * Math.max(0, state.voice.quick.value);
function accentTurn(state, own2) {
  const free = Math.max(1, Math.abs(own2));
  return held(own2 + held(state.springs.turn.value, ACCENT.turnMost), [free, free + 0.2]);
}
var accentSway = (state) => state.springs.sway.value;
function held(value, [free, most]) {
  const size = Math.abs(value);
  return size <= free ? value : Math.sign(value) * (free + (most - free) * Math.tanh((size - free) / (most - free)));
}
function accented(feeling, state, out) {
  layInto(feeling, out);
  const now = state.springs;
  const wide = held(now.wide.value, ACCENT.wideMost);
  const squint = held(now.squint.value, ACCENT.squintMost);
  const voice = voiceHead(state);
  out.nod += now.nod.value + voice.nod;
  out.lift += now.lift.value + voice.lift;
  out.roll += now.roll.value + voice.roll;
  out.gazeX += held(now.gazeX.value, ACCENT.gazeMost);
  out.gazeY += held(now.gazeY.value, ACCENT.gazeMost);
  out.eyeSize *= (1 + ACCENT.wideSize * wide) * (1 + ACCENT.squintSize * squint);
  out.eyeTall *= (1 + ACCENT.wideTall * wide) * (1 + ACCENT.squintTall * squint);
  out.lidTop += ACCENT.wideLids * wide;
  out.lidBottom += ACCENT.wideLids * wide;
  out.sag += now.sag.value - VOICE.shoulders * state.voice.phrase.value;
  out.lean += now.lean.value + VOICE.lean * state.voice.phrase.value;
  return out;
}

// src/core/activities.ts
var ACTIVITY_NAMES = ["idle", "listening", "thinking", "speaking", "working"];
var ADDED = ["eyeTilt", "gazeX", "gazeY", "nod", "roll", "lean", "lift", "sag", "swirl"];
var SCALED = ["eyeWide", "eyeTall", "eyeSize", "glow", "shoulders"];
var WAVES = ["fur", "furPace", "furRag", "furFine", "furLength"];
var LAYERS = {
  idle: null,
  // The colours turn one way and slow down. It leans in with tall, wide-open eyes. The feeling's waves stand about a third taller and run at three tenths of their pace.
  listening: {
    hue: 40,
    flow: 0.4,
    add: { eyeTilt: -15, nod: 0.07, lean: 0.07, lift: 0.01, sag: -8e-3 },
    times: { eyeWide: 1.08, eyeTall: 1.14, eyeSize: 1.2, shoulders: 0.98 },
    waves: { fur: 1.35, furPace: 0.3 }
  },
  // The colours turn the other way, quicken and swirl. The eyes go up and to one side and the head follows a little. The feeling's waves are a little lower, faster and shorter.
  thinking: {
    hue: -40,
    flow: 1.5,
    add: { eyeTilt: -11, gazeX: 0.9, gazeY: 1.3, nod: -0.1, roll: 0.1, swirl: 0.5 },
    times: { eyeSize: 0.96, shoulders: 0.98 },
    waves: { fur: 0.8, furPace: 1.6, furLength: 0.6 }
  },
  // The colours turn half as far as thinking's and flow fastest. The eyes open a little and brighten and the head comes forward. The feeling's waves are hardly changed.
  speaking: {
    hue: -20,
    flow: 2.5,
    add: { nod: 0.02, lean: 0.03, lift: 6e-3 },
    times: { eyeTall: 1.05, eyeSize: 1.1, glow: 1.4 },
    waves: { fur: 1.05, furPace: 1.1 }
  },
  working: null
};
function valuesFor(activity) {
  var _a, _b, _c, _d, _e;
  const layer = LAYERS[activity];
  const values = { hue: (_a = layer == null ? void 0 : layer.hue) != null ? _a : 0, flowPace: (_b = layer == null ? void 0 : layer.flow) != null ? _b : 1 };
  for (const key of ADDED) values[key] = (_c = layer == null ? void 0 : layer.add[key]) != null ? _c : 0;
  for (const key of SCALED) values[key] = (_d = layer == null ? void 0 : layer.times[key]) != null ? _d : 1;
  for (const key of WAVES) values[key] = (_e = layer == null ? void 0 : layer.waves[key]) != null ? _e : 1;
  return values;
}
var ACTIVITY_VALUES = fromEntries(ACTIVITY_NAMES.map((name) => [name, valuesFor(name)]));
function layered(feeling, activity, out) {
  layInto(feeling, out);
  const values = typeof activity === "string" ? ACTIVITY_VALUES[activity] : activity;
  out.hue += values.hue * out.hueTake;
  out.flowPace *= values.flowPace;
  for (let i = 0; i < ADDED.length; i++) out[ADDED[i]] += values[ADDED[i]];
  for (let i = 0; i < SCALED.length; i++) out[SCALED[i]] *= values[SCALED[i]];
  for (let i = 0; i < WAVES.length; i++) out[WAVES[i]] *= values[WAVES[i]];
  return out;
}

// src/core/colours.ts
var TINT_SHARE = 0.35;
var HEAD_SHARE = 0.5;
var PARTS = ["turn", "tint", "feelings"];
var HEX = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i;
var shown = (value) => typeof value === "string" ? `"${value}"` : String(value);
function rgbFrom(hex, where) {
  if (typeof hex !== "string" || !HEX.test(hex)) throw new Error(`visi: ${where} is ${shown(hex)}. It must be a hex colour such as "#3b6cff"`);
  const digits = hex.length === 4 ? [...hex.slice(1)].map((digit) => digit + digit).join("") : hex.slice(1);
  const part = (at) => parseInt(digits.slice(at, at + 2), 16) / 255;
  return [part(0), part(2), part(4)];
}
var mixed = (from, to, share) => [from[0] + (to[0] - from[0]) * share, from[1] + (to[1] - from[1]) * share, from[2] + (to[2] - from[2]) * share];
function along(list, place) {
  const at = Math.min(1, Math.max(0, place)) * (list.length - 1);
  const before = Math.floor(at);
  return mixed(list[before], list[Math.min(list.length - 1, before + 1)], at - before);
}
function feelingsWith(colours) {
  if (colours === void 0) return FEELINGS;
  if (colours === null || typeof colours !== "object" || Array.isArray(colours)) throw new Error("visi: colours must be an object with any of turn, tint and feelings");
  for (const part of Object.keys(colours)) if (!PARTS.includes(part)) throw new Error(`visi: colours has no part named "${part}". Its parts are turn, tint and feelings`);
  const { turn, tint, feelings } = colours;
  if (turn !== void 0 && !(typeof turn === "number" && Number.isFinite(turn))) throw new Error(`visi: colours.turn is ${shown(turn)}. It must be a number of degrees`);
  const towards2 = tint === void 0 ? null : rgbFrom(tint, "colours.tint");
  if (feelings !== void 0 && (feelings === null || typeof feelings !== "object" || Array.isArray(feelings))) throw new Error("visi: colours.feelings must be an object of feelings, each with a list of hex colours");
  const own2 = {};
  for (const [name, list] of Object.entries(feelings != null ? feelings : {})) {
    if (!FEELING_NAMES.includes(name)) throw new Error(`visi: colours.feelings has no feeling named "${name}". The feelings are ${FEELING_NAMES.join(", ")}`);
    if (!Array.isArray(list)) throw new Error(`visi: colours.feelings.${name} is ${shown(list)}. It must be a list of two or more hex colours`);
    if (list.length < 2) throw new Error(`visi: colours.feelings.${name} has ${list.length === 1 ? "1 colour" : "no colours"}. It needs two or more`);
    own2[name] = list.map((hex, i) => rgbFrom(hex, `colours.feelings.${name}[${i}]`));
  }
  const changed = (flat2) => {
    const out2 = [];
    for (let i = 0; i < flat2.length; i += 3) {
      let colour = [flat2[i], flat2[i + 1], flat2[i + 2]];
      if (turn !== void 0) colour = turned(colour, turn);
      if (towards2) colour = mixed(colour, towards2, TINT_SHARE);
      out2.push(...colour);
    }
    return out2;
  };
  const out = {};
  for (const name of FEELING_NAMES) {
    const list = own2[name];
    const designed = FEELINGS[name];
    if (!list && turn === void 0 && !towards2) {
      out[name] = designed;
      continue;
    }
    const ramp = list ? flatMap(HEAD_RAMP, (_, i) => along(list, HEAD_SHARE * i / (HEAD_RAMP.length - 1))) : designed.ramp;
    const body2 = list ? bodyFrom(along(list, HEAD_SHARE), along(list, (1 + HEAD_SHARE) / 2), along(list, 1)) : designed.body;
    out[name] = __spreadProps(__spreadValues({}, designed), { ramp: changed(ramp), body: changed(body2) });
  }
  return out;
}

// src/core/pad.ts
var PAD_POINTS = {
  calm: { pleasure: 0.7, arousal: -1, dominance: 0.4 },
  warm: { pleasure: 0.5, arousal: 0, dominance: 0.25 },
  curious: { pleasure: 1, arousal: 1, dominance: -1 },
  unsure: { pleasure: -0.25, arousal: 0.25, dominance: -0.5 },
  delighted: { pleasure: 1, arousal: 1, dominance: 1 },
  startled: { pleasure: -1, arousal: 1, dominance: -1 },
  angry: { pleasure: -1, arousal: 1, dominance: 1 },
  deflated: { pleasure: -1, arousal: -1, dominance: -1 },
  docile: { pleasure: 1, arousal: -1, dominance: -1 },
  disdainful: { pleasure: -1, arousal: -1, dominance: 1 },
  neutral: { pleasure: 0, arousal: 0, dominance: 0 }
};
var POWER = 4;
var ON_POINT = 1e-4;
var distance = (a, b) => Math.hypot(a.pleasure - b.pleasure, a.arousal - b.arousal, a.dominance - b.dominance);
var clamp = (v) => Math.min(1, Math.max(-1, v));
var clampPad = (at) => ({ pleasure: clamp(at.pleasure), arousal: clamp(at.arousal), dominance: clamp(at.dominance) });
function sharesAt(at) {
  const shares = {};
  const on = FEELING_NAMES.find((name) => distance(at, PAD_POINTS[name]) < ON_POINT);
  let total = 0;
  for (const name of FEELING_NAMES) {
    shares[name] = on ? name === on ? 1 : 0 : 1 / Math.pow(distance(at, PAD_POINTS[name]), POWER);
    total += shares[name];
  }
  for (const name of FEELING_NAMES) shares[name] /= total;
  return shares;
}
var SPROUT_KIND = ["sproutAt", "sproutSpread", "sproutTall", "sproutFat", "sproutBud", "sproutBeat", "sproutDroop", "sproutCount", "sproutUp", "sproutJolt"];
function feelingsFor(feelings, overrides) {
  if (!overrides) return feelings;
  const out = __spreadValues({}, feelings);
  for (const name of FEELING_NAMES) if (overrides[name]) out[name] = __spreadValues(__spreadValues({}, feelings[name]), overrides[name]);
  return out;
}
function feelingAt(at, out, feelings = FEELINGS) {
  const shares = sharesAt(at);
  const first = feelings[FEELING_NAMES[0]];
  for (const key of Object.keys(first)) {
    const sample = first[key];
    if (typeof sample === "number") {
      let sum = 0;
      for (const name of FEELING_NAMES) sum += shares[name] * feelings[name][key];
      out[key] = sum;
    } else {
      const list = out[key];
      for (let i = 0; i < sample.length; i++) {
        let sum = 0;
        for (const name of FEELING_NAMES) sum += shares[name] * feelings[name][key][i];
        list[i] = sum;
      }
    }
  }
  let most = 0;
  let from = null;
  for (const name of FEELING_NAMES) {
    const showing = shares[name] * feelings[name].sprout;
    if (showing > most) {
      most = showing;
      from = feelings[name];
    }
  }
  if (from) for (const key of SPROUT_KIND) out[key] = from[key];
  return out;
}
function padFor(feeling) {
  if (typeof feeling !== "string") return clampPad(feeling);
  const point = PAD_POINTS[feeling];
  if (!point) throw new Error(`visi: no feeling named "${feeling}"`);
  return __spreadValues({}, point);
}

// src/core/parts/curve.ts
function stretch(a, b, c, d, t) {
  const t2 = t * t;
  const t3 = t2 * t;
  return ((1 - 3 * t + 3 * t2 - t3) * a + (4 - 6 * t2 + 3 * t3) * b + (1 + 3 * t + 3 * t2 - 3 * t3) * c + t3 * d) / 6;
}
function curve(points) {
  const n = points.length;
  const before = [2 * points[0][0] - points[1][0], points[1][1]];
  const after = [2 * points[n - 1][0] - points[n - 2][0], 2 * points[n - 1][1] - points[n - 2][1]];
  const guides = [before, ...points, after];
  const xAt = (i, t) => stretch(guides[i][0], guides[i + 1][0], guides[i + 2][0], guides[i + 3][0], t);
  const yAt = (i, t) => stretch(guides[i][1], guides[i + 1][1], guides[i + 2][1], guides[i + 3][1], t);
  const starts = [];
  for (let i = 0; i < n - 1; i++) starts.push(xAt(i, 0));
  const first = starts[0];
  const last = xAt(n - 2, 1);
  return (at) => {
    if (at <= first) return yAt(0, 0);
    if (at >= last) return yAt(n - 2, 1);
    let i = 0;
    while (i < n - 2 && at > starts[i + 1]) i++;
    let low = 0;
    let high = 1;
    for (let step = 0; step < 32; step++) {
      const mid = (low + high) / 2;
      if (xAt(i, mid) < at) low = mid;
      else high = mid;
    }
    return yAt(i, (low + high) / 2);
  };
}

// src/core/parts/heads.ts
var SAMPLES = 512;
function widthsFor(shape) {
  const out = [];
  for (let i = 0; i < SAMPLES; i++) {
    const y = -1 + 2 * i / (SAMPLES - 1);
    const below = y < shape.mid;
    const u = Math.min(1, below ? (shape.mid - y) / (shape.mid + 1) : (y - shape.mid) / (1 - shape.mid));
    const n = below ? shape.low : shape.high;
    out.push(shape.wide * Math.pow(Math.max(0, 1 - Math.pow(u, n)), 1 / n));
  }
  return out;
}
var FULL_JAW = 1.1;
function head(spec) {
  return {
    name: spec.name,
    half: spec.half,
    widths: widthsFor(spec),
    full: widthsFor(__spreadProps(__spreadValues({}, spec), { low: spec.low + FULL_JAW })),
    wide: spec.wide,
    depth: spec.depth,
    drift: 0,
    pivot: spec.pivot * spec.half,
    eyes: {
      x: spec.eyes.fx * spec.wide,
      y: spec.eyes.fy * spec.half,
      halfWide: spec.eyes.w / 2,
      halfTall: spec.eyes.h / 2,
      tilt: spec.eyes.tilt,
      pill: spec.eyes.pill,
      swing: spec.eyes.swing
    }
  };
}
var TALL_PILLS = { fy: 0.05, w: 0.03, h: 0.052, tilt: 0, pill: 1, swing: 0 };
var SMALL_WIDE_SET = { fx: 0.58, fy: -0.15, w: 0.022, h: 0.022, tilt: 0, pill: 1, swing: 0 };
var LEVEL_BARS = { fx: 0.49, fy: 0.15, w: 0.052, h: 0.036, tilt: 0, pill: 1, swing: 0.5 };
var ROUND_AND_BIG = { fx: 0.42, fy: -0.05, w: 0.058, h: 0.062, tilt: 0, pill: 1, swing: 0 };
var LONG_PILLS = { fx: 0.5, fy: 0.15, w: 0.052, h: 0.1, tilt: 0, pill: 1, swing: 0 };
var ROUND = { fx: 0.45, fy: -0.15, w: 0.08, h: 0.08, tilt: 0, pill: 1, swing: 0 };
var SMALL_NEAR_ROUND = { fx: 0.6, fy: 0, w: 0.052, h: 0.06, tilt: 0, pill: 1, swing: 0 };
var DEPTH = 1.1;
var HEADS = {
  small: head({ name: "Small", half: 0.105, wide: 0.115, mid: -0.1, low: 2.1, high: 2, depth: DEPTH, pivot: -0.24, eyes: SMALL_WIDE_SET }),
  // Its turning point is 0.110 units above its chin, on a line fitted to the other heads' turning points: 0.042 plus 0.36 of the half height.
  capsule: head({ name: "Capsule", half: 0.19, wide: 0.105, mid: 0, low: 3.2, high: 3.2, depth: DEPTH, pivot: -0.42, eyes: LONG_PILLS }),
  big: head({ name: "Big", half: 0.17, wide: 0.16, mid: -0.15, low: 2.3, high: 2.1, depth: DEPTH, pivot: -0.41, eyes: ROUND_AND_BIG }),
  block: head({ name: "Block", half: 0.12, wide: 0.125, mid: 0.6, low: 2.6, high: 2.95, depth: DEPTH, pivot: -0.3, eyes: LEVEL_BARS }),
  pebble: head({ name: "Pebble", half: 0.115, wide: 0.16, mid: -0.1, low: 1.9, high: 1.8, depth: DEPTH, pivot: -0.26, eyes: __spreadProps(__spreadValues({}, TALL_PILLS), { fx: 0.41 }) }),
  drop: head({ name: "Drop", half: 0.17, wide: 0.12, mid: -0.35, low: 2.2, high: 1.55, depth: DEPTH, pivot: -0.42, eyes: __spreadProps(__spreadValues({}, TALL_PILLS), { fx: 0.4 }) }),
  dome: head({ name: "Dome", half: 0.13, wide: 0.135, mid: -0.7, low: 5, high: 2, depth: DEPTH, pivot: -0.35, eyes: ROUND }),
  // Its turning point leaves 0.0598 of room for a neck, as Small has.
  loaf: head({ name: "Loaf", half: 0.095, wide: 0.19, mid: 0, low: 3.2, high: 3.2, depth: DEPTH, pivot: -0.16, eyes: SMALL_NEAR_ROUND })
};
var HEAD_NAMES = Object.keys(HEADS);

// src/core/parts/bodies.ts
var SPAN = 0.7;
function body(name, points, set = {}) {
  var _a, _b;
  const at = curve(points);
  const widths2 = [];
  for (let i = 0; i < SAMPLES; i++) widths2.push(at(SPAN * (1 - i / (SAMPLES - 1))));
  const drawn = widths2[SAMPLES - 1];
  const drawnWidest = Math.max(...widths2);
  const neck = (_a = set.neck) != null ? _a : points[0][1];
  for (let i = 0; i < SAMPLES; i++) {
    const moved = widths2[i] + (neck - drawn) * (1 - Math.min(1, Math.max(0, (widths2[i] - drawn) / (drawnWidest - drawn))));
    widths2[i] = neck + (moved - neck) * ((_b = set.shoulders) != null ? _b : 1);
  }
  return { name, widths: widths2, top: 0, base: -SPAN, neck, widest: Math.max(...widths2) };
}
var BODIES = {
  mountain: body("Mountain", [[0, 0.058], [0.025, 0.066], [0.07, 0.24], [0.14, 0.335], [0.3, 0.385], [0.7, 0.4]], { shoulders: 0.9 }),
  column: body("Column", [[0, 0.06], [0.03, 0.13], [0.08, 0.165], [0.2, 0.175], [0.7, 0.18]], { neck: 0.045 }),
  square: body("Square", [[0, 0.05], [0.03, 0.05], [0.05, 0.085], [0.085, 0.29], [0.125, 0.338], [0.3, 0.35], [0.7, 0.35]], { neck: 0.047 }),
  longneck: body("Long neck", [[0, 0.03], [0.1, 0.032], [0.16, 0.06], [0.26, 0.16], [0.45, 0.22], [0.7, 0.25]]),
  slight: body("Slight", [[0, 0.04], [0.04, 0.1], [0.12, 0.15], [0.6, 0.19]]),
  shrug: body("Shrug", [[0, 0.055], [0.02, 0.062], [0.05, 0.2], [0.09, 0.238], [0.16, 0.25], [0.7, 0.26]]),
  taper: body("Taper", [[0, 0.035], [0.05, 0.045], [0.1, 0.11], [0.2, 0.14], [0.45, 0.17], [0.7, 0.2]])
};
var BODY_NAMES = Object.keys(BODIES);

// src/core/parts/figure.ts
var TUCK = 0.03;
var HEAD_LIFT = 0.15;
var TURN_RANGE = 38;
var FAR_EYE = 63;
var SQUASH = 0.8;
var EDGE = 4e-3;
var SLICE = { deep: [0.96, 1.04], deepFrom: -0.64, deepTo: 0.43, driftFrom: -0.75, driftTo: 0.64 };
var smooth = (from, to, v) => {
  const t = Math.min(1, Math.max(0, (v - from) / (to - from)));
  return t * t * (3 - 2 * t);
};
var mix = (a, b, t) => a + (b - a) * t;
function roomOf(head2) {
  let least = Infinity;
  for (let i = 0; i < SAMPLES; i++) {
    const y = -head2.half + 2 * head2.half * i / (SAMPLES - 1);
    const share = y / head2.half;
    const deep = head2.depth * mix(SLICE.deep[0], SLICE.deep[1], smooth(SLICE.deepFrom, SLICE.deepTo, share));
    const back = head2.drift * head2.wide * mix(1, -1, smooth(SLICE.driftFrom, SLICE.driftTo, share));
    for (let k = 0; k < 32; k++) {
      const a = 2 * Math.PI * k / 32;
      least = Math.min(least, Math.hypot(head2.widths[i] * Math.cos(a), y - head2.pivot, back + head2.widths[i] * deep * Math.sin(a)));
    }
  }
  return least * SQUASH - EDGE;
}
function allowed(head2, body2) {
  return BODIES[body2].neck <= roomOf(HEADS[head2]);
}
var PAIRS = flatMap(HEAD_NAMES, (head2) => BODY_NAMES.filter((body2) => allowed(head2, body2)).map((body2) => ({ head: head2, body: body2 })));
var FIGURES = {
  keeper: { head: "small", body: "mountain", sink: 0.045 },
  visitor: { head: "capsule", body: "slight", sink: 0.03 },
  sprout: { head: "big", body: "slight", sink: 0.035 },
  sentinel: { head: "block", body: "square", sink: 0.01 },
  lantern: { head: "pebble", body: "column", sink: 0.03 },
  flame: { head: "drop", body: "taper", sink: 0.03 },
  warden: { head: "dome", body: "square", sink: 0.03 }
};
var FIGURE_NAMES = Object.keys(FIGURES);
function figureName(pair) {
  var _a;
  return (_a = FIGURE_NAMES.find((name) => FIGURES[name].head === pair.head && FIGURES[name].body === pair.body)) != null ? _a : null;
}
var OVAL_WIDE = 0.775;
var INSET = 0.19;
var PULL = 0.88;
var PLACES = 180;
var read = (list, t) => {
  const at = Math.min(1, Math.max(0, t)) * (list.length - 1);
  const low = Math.min(list.length - 2, Math.floor(at));
  return mix(list[low], list[low + 1], at - low);
};
function pullsFor(head2, half, wide) {
  const ovalX = OVAL_WIDE * wide;
  const ovalY = half - INSET * half;
  const pulls = new Float32Array(PLACES + 1);
  for (let k = 0; k <= PLACES; k++) {
    const place = Math.PI * k / PLACES;
    const x = Math.sin(place) * ovalX;
    const y = Math.cos(place) * ovalY;
    let inside = 0;
    let outside = 4;
    for (let step = 0; step < 24; step++) {
      const share = 0.5 * (inside + outside);
      const within = Math.abs(y * share) <= half && x * share <= read(head2, (y * share + half) / (2 * half));
      if (within) inside = share;
      else outside = share;
    }
    pulls[k] = Math.min(1, PULL * inside);
  }
  return pulls;
}
function pullAt(figure, place) {
  return read(figure.pulls, Math.abs(place - 2 * Math.PI * Math.round(place / (2 * Math.PI))) / Math.PI);
}
function figureFor(pair) {
  const head2 = HEADS[pair.head];
  const body2 = BODIES[pair.body];
  const named = figureName(pair);
  const top = Math.min(-head2.half + (named ? FIGURES[named].sink : TUCK), head2.pivot);
  const widths2 = Float32Array.from(head2.widths);
  const figure = {
    wide: head2.wide,
    half: head2.half,
    pivot: head2.pivot,
    depth: head2.depth,
    drift: head2.drift,
    eyes: __spreadValues({}, head2.eyes),
    top,
    base: top + body2.base - body2.top,
    neck: body2.neck,
    widest: body2.widest,
    head: widths2,
    full: Float32Array.from(head2.full),
    body: Float32Array.from(body2.widths),
    turn: TURN_RANGE,
    pulls: pullsFor(widths2, head2.half, head2.wide)
  };
  const round = Math.asin(Math.min(1, head2.eyes.x / headWidthAt(figure, head2.eyes.y))) * 180 / Math.PI;
  figure.turn = Math.min(TURN_RANGE, FAR_EYE - round);
  return figure;
}
function mixFigures(a, b, t) {
  const row = (from, to) => from.map((value, i) => mix(value, to[i], t));
  const eyes = {};
  for (const key of Object.keys(a.eyes)) eyes[key] = mix(a.eyes[key], b.eyes[key], t);
  return {
    wide: mix(a.wide, b.wide, t),
    half: mix(a.half, b.half, t),
    pivot: mix(a.pivot, b.pivot, t),
    depth: mix(a.depth, b.depth, t),
    drift: mix(a.drift, b.drift, t),
    eyes,
    top: mix(a.top, b.top, t),
    base: mix(a.base, b.base, t),
    neck: mix(a.neck, b.neck, t),
    widest: mix(a.widest, b.widest, t),
    head: row(a.head, b.head),
    full: row(a.full, b.full),
    body: row(a.body, b.body),
    turn: mix(a.turn, b.turn, t),
    pulls: row(a.pulls, b.pulls)
  };
}
function headWidthAt(figure, y) {
  const at = Math.min(1, Math.max(0, (y + figure.half) / (2 * figure.half))) * (SAMPLES - 1);
  const low = Math.min(SAMPLES - 2, Math.floor(at));
  return mix(figure.head[low], figure.head[low + 1], at - low);
}
function crownAt(figure, x) {
  for (let i = SAMPLES - 1; i > 0; i--) {
    if (figure.head[i - 1] >= x) {
      const span = figure.head[i - 1] - figure.head[i];
      const t = span > 1e-6 ? (figure.head[i - 1] - x) / span : 0;
      return -figure.half + 2 * figure.half * (i - 1 + Math.min(1, Math.max(0, t))) / (SAMPLES - 1);
    }
    if (figure.head[i - 1] < figure.head[i]) return -figure.half + 2 * figure.half * i / (SAMPLES - 1);
  }
  return -figure.half;
}
function eyeRoom(figure, gaze) {
  const { x, y, halfWide, halfTall } = figure.eyes;
  let face = Infinity;
  for (const at of [y - halfTall, y, y + halfTall]) face = Math.min(face, headWidthAt(figure, at));
  const outward = (face - 8e-3 - x - gaze) / halfWide;
  const inward = (x - 4e-3) / halfWide;
  return Math.max(0.3, Math.min(outward, inward));
}
function tableFor(figure, bytes = new Uint8Array(SAMPLES * 3 * 4)) {
  let headRange = 1e-6;
  let bodyRange = 1e-6;
  for (let i = 0; i < SAMPLES; i++) {
    headRange = Math.max(headRange, figure.head[i] * figure.head[i], figure.full[i] * figure.full[i]);
    bodyRange = Math.max(bodyRange, figure.body[i]);
  }
  const rows = [
    { values: figure.head, range: headRange, power: 2 },
    { values: figure.full, range: headRange, power: 2 },
    { values: figure.body, range: bodyRange, power: 1 }
  ];
  const norm = new Float32Array(SAMPLES);
  const sampleNorm = (along) => {
    const f = Math.min(1, Math.max(0, along)) * (SAMPLES - 1);
    const i0 = Math.min(SAMPLES - 2, Math.floor(f));
    return norm[i0] + (norm[i0 + 1] - norm[i0]) * (f - i0);
  };
  const bodySpan = Math.max(figure.top - figure.base, 1e-5);
  rows.forEach(({ values, range, power }, row) => {
    for (let i = 0; i < SAMPLES; i++) {
      const n = Math.min(Math.max((power === 2 ? values[i] * values[i] : values[i]) / range, 0), 1);
      norm[i] = n;
      const packed = Math.round(n * 65535);
      const at = (row * SAMPLES + i) * 4;
      bytes[at] = packed >> 8;
      bytes[at + 1] = packed & 255;
    }
    const reachAlong = row < 2 ? 0.016 : 0.004 / bodySpan;
    for (let i = 0; i < SAMPLES; i++) {
      const along = i / (SAMPLES - 1);
      const low = Math.max(along - reachAlong, 0);
      const high = Math.min(along + reachAlong, 1);
      let slopeNorm;
      if (row < 2) {
        const sDim = (sampleNorm(high) - sampleNorm(low)) / (2 * (high - low));
        slopeNorm = sDim / 32 + 0.5;
      } else {
        const sBody = (sampleNorm(high) - sampleNorm(low)) * bodyRange / 0.008;
        slopeNorm = sBody / 16 + 0.5;
      }
      const sPacked = Math.round(Math.min(Math.max(slopeNorm, 0), 1) * 65535);
      const at = (row * SAMPLES + i) * 4;
      bytes[at + 2] = sPacked >> 8;
      bytes[at + 3] = sPacked & 255;
    }
  });
  return { width: SAMPLES, height: 3, bytes, headRange, bodyRange };
}

// src/core/state.ts
var SIZE_MOST = 3;
var LEAD_MOST = 2;
var SETTINGS = ["size", "speed", "side", "lead"];
var MADE = /* @__PURE__ */ new WeakMap();
var madeOf = (visi) => MADE.get(visi);
var unit = (value) => Math.min(1, Math.max(0, value));
function pairFor(asked, now) {
  var _a, _b, _c, _d;
  if (asked.figure !== void 0 && !(asked.figure in FIGURES)) throw new Error(`visi: no figure named "${asked.figure}"`);
  const named = asked.figure === void 0 ? void 0 : FIGURES[asked.figure];
  const head2 = (_b = (_a = asked.head) != null ? _a : named == null ? void 0 : named.head) != null ? _b : now == null ? void 0 : now.head;
  const body2 = (_d = (_c = asked.body) != null ? _c : named == null ? void 0 : named.body) != null ? _d : now == null ? void 0 : now.body;
  if (head2 === void 0 || body2 === void 0) throw new Error("visi: createVisi needs a figure, or a head and a body");
  if (!(head2 in HEADS)) throw new Error(`visi: no head named "${head2}"`);
  if (!(body2 in BODIES)) throw new Error(`visi: no body named "${body2}"`);
  if (!allowed(head2, body2)) throw new Error(`visi: ${clash(head2, body2)}`);
  return { head: head2, body: body2 };
}
var clash = (head2, body2) => `the ${head2} head cannot sit on the ${body2} body: its neck is too wide to end inside that head`;
var own = (table, name) => typeof name === "string" && Object.prototype.hasOwnProperty.call(table, name);
var shown2 = (value) => typeof value === "string" ? `"${value}"` : String(value);
var PARTS2 = ["feeling", "hold", "activity", "spikiness", "figure", "head", "body", "restingMood", "form"];
function check(asked, where) {
  if (asked === null || typeof asked !== "object" || Array.isArray(asked)) throw new Error(`visi: ${where} must be an object`);
  const wrong = (problem) => new Error(`visi: in ${where}, ${problem}`);
  const given = asked;
  for (const part of Object.keys(given)) if (!PARTS2.includes(part)) throw wrong(`there is no part named "${part}"`);
  const feeling = (part, value) => {
    if (typeof value === "string") {
      if (!own(PAD_POINTS, value)) throw wrong(`no feeling named "${value}"`);
      return;
    }
    const point = value;
    const numbers = point !== null && typeof point === "object" && [point.pleasure, point.arousal, point.dominance].every((axis) => typeof axis === "number" && Number.isFinite(axis));
    if (!numbers) throw wrong(`${part} must be a feeling's name or a point in pleasure, arousal and dominance`);
    if (point.until !== void 0 && point.until !== null && !(typeof point.until === "number" && Number.isFinite(point.until))) throw wrong(`${part}.until is ${shown2(point.until)}. It must be a time in milliseconds or null`);
  };
  if (given.feeling !== void 0 && given.feeling !== null) feeling("feeling", given.feeling);
  if (given.restingMood !== void 0) feeling("restingMood", given.restingMood);
  const { hold, activity, spikiness, form, figure, head: head2, body: body2 } = given;
  if (hold !== void 0) {
    if (!(typeof hold === "number" && Number.isFinite(hold) && hold >= 0)) throw wrong(`hold is ${shown2(hold)}. It must be a number of seconds, 0 or more`);
    if (given.feeling === void 0 || given.feeling === null) throw wrong("hold needs a feeling to hold");
  }
  if (activity !== void 0 && !ACTIVITY_NAMES.includes(activity)) throw wrong(`no activity named ${shown2(activity)}`);
  if (spikiness !== void 0 && !(typeof spikiness === "number" && Number.isFinite(spikiness))) throw wrong(`spikiness is ${shown2(spikiness)}. It must be a number`);
  if (form !== void 0 && form !== "figure" && form !== "ball") throw wrong(`no form named ${shown2(form)}`);
  if (figure !== void 0 && !own(FIGURES, figure)) throw wrong(`no figure named ${shown2(figure)}`);
  if (head2 !== void 0 && !own(HEADS, head2)) throw wrong(`no head named ${shown2(head2)}`);
  if (body2 !== void 0 && !own(BODIES, body2)) throw wrong(`no body named ${shown2(body2)}`);
  const named = figure === void 0 ? void 0 : FIGURES[figure];
  const pair = { head: head2 != null ? head2 : named == null ? void 0 : named.head, body: body2 != null ? body2 : named == null ? void 0 : named.body };
  if (pair.head !== void 0 && pair.body !== void 0 && !allowed(pair.head, pair.body)) throw wrong(clash(pair.head, pair.body));
}
function restingFor(mood) {
  return padFor(mood != null ? mood : "neutral");
}
function createVisi(options) {
  var _a, _b, _c;
  const pair = pairFor(options != null ? options : {});
  const balls = (_a = options.ballWhileWorking) != null ? _a : true;
  const feelings = feelingsWith(options.colours);
  const presets = {};
  if (options.presets !== void 0) {
    if (options.presets === null || typeof options.presets !== "object" || Array.isArray(options.presets)) throw new Error("visi: presets must be an object of presets by name");
    for (const [name, preset] of Object.entries(options.presets)) {
      check(preset, `preset "${name}"`);
      presets[name] = __spreadValues({}, preset);
    }
  }
  let state = {
    head: pair.head,
    body: pair.body,
    restingMood: restingFor(options == null ? void 0 : options.restingMood),
    feeling: null,
    activity: "idle",
    form: "figure",
    spikiness: unit((_b = options.spikiness) != null ? _b : SPIKINESS)
  };
  const listeners = /* @__PURE__ */ new Set();
  let returning = null;
  const live = { voice: null, over: EASED.over, settleAt: null, turn: 0, asked: /* @__PURE__ */ new Set() };
  const change = (next, over = EASED.over, settleMotion = false) => {
    if (next.activity !== void 0 && next.activity !== state.activity) {
      live.voice = null;
      live.turn++;
    }
    if (next.feeling !== void 0 || next.restingMood !== void 0 && state.feeling === null) {
      live.over = over;
      live.settleAt = settleMotion && next.feeling ? Date.now() + over * 1e3 : null;
    }
    state = __spreadValues(__spreadValues({}, state), next);
    for (const listener of listeners) listener();
  };
  let gathering = null;
  const acting = (activity) => {
    if (gathering) clearTimeout(gathering);
    gathering = null;
    if (!balls) return { activity };
    if (activity === "working") {
      if (state.form !== "ball") {
        gathering = setTimeout(() => {
          gathering = null;
          change({ form: "ball" });
        }, WORK_WAIT * 1e3);
      }
      return { activity };
    }
    return { activity, form: state.activity === "working" ? "figure" : state.form };
  };
  const act = (activity) => {
    if (activity !== state.activity) change(acting(activity));
  };
  const playing = (feeling, until) => {
    if (returning) clearTimeout(returning);
    returning = null;
    if (feeling === null) return { feeling: null };
    if (until !== null) {
      returning = setTimeout(() => {
        returning = null;
        change({ feeling: null });
      }, Math.max(0, until - Date.now()));
    }
    return { feeling: __spreadProps(__spreadValues({}, padFor(feeling)), { until }) };
  };
  const visi = {
    get state() {
      return state;
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    feel(feeling, held2) {
      const { hold, over, settleMotion } = held2 != null ? held2 : {};
      if (over !== void 0 && !(typeof over === "number" && Number.isFinite(over))) throw new Error(`visi: in feel(), over is ${shown2(over)}. It must be a number of seconds`);
      if (settleMotion !== void 0 && typeof settleMotion !== "boolean") throw new Error("visi: in feel(), settleMotion must be true or false");
      const duration = over === void 0 ? EASED.over : Math.min(EASED.most, Math.max(EASED.least, over));
      change(playing(feeling, hold === void 0 ? null : Date.now() + hold * 1e3), duration, settleMotion);
    },
    setRestingMood(mood) {
      change({ restingMood: padFor(mood) });
    },
    idle: () => act("idle"),
    listen: () => act("listening"),
    think: () => act("thinking"),
    speak: () => act("speaking"),
    work: () => act("working"),
    accent(kind, settings) {
      if (kind !== void 0 && !ACCENT_NAMES.includes(kind)) throw new Error(`visi: no accent named ${shown2(kind)}. The accents are ${ACCENT_NAMES.join(", ")}`);
      const wrong = (problem) => new Error(`visi: in accent(), ${problem}`);
      if (settings !== void 0 && (settings === null || typeof settings !== "object" || Array.isArray(settings))) throw wrong("the settings must be an object with any of size, speed, side and lead");
      const given = settings != null ? settings : {};
      for (const part of Object.keys(given)) if (!SETTINGS.includes(part)) throw wrong(`there is no setting named "${part}". The settings are size, speed, side and lead`);
      const { size, speed, side, lead } = given;
      if (size !== void 0 && !(typeof size === "number" && Number.isFinite(size) && size >= 0)) throw wrong(`size is ${shown2(size)}. It must be a number, 0 or more`);
      if (speed !== void 0 && !(typeof speed === "number" && Number.isFinite(speed) && speed > 0)) throw wrong(`speed is ${shown2(speed)}. It must be a number above 0`);
      if (side !== void 0 && side !== "left" && side !== "right") throw wrong(`side is ${shown2(side)}. It must be "left" or "right"`);
      if (lead !== void 0 && !(typeof lead === "number" && Number.isFinite(lead) && lead >= 0)) throw wrong(`lead is ${shown2(lead)}. It must be a number of seconds, 0 or more`);
      if (state.form !== "figure" || !canAccent(state.activity, kind)) return;
      const ask = { which: kind != null ? kind : "any", options: {} };
      if (size !== void 0) ask.options.size = Math.min(SIZE_MOST, size);
      if (speed !== void 0) ask.options.speed = speed;
      if (side !== void 0) ask.options.side = side === "left" ? -1 : 1;
      if (lead !== void 0) ask.lead = Math.min(LEAD_MOST, lead);
      for (const told of live.asked) told(ask);
    },
    voice(level) {
      if (level !== null && !(typeof level === "number" && Number.isFinite(level))) throw new Error(`visi: voice() was given ${shown2(level)}. It takes a number from 0 to 1, or null`);
      live.voice = level === null ? null : unit(level);
    },
    form(form) {
      if (gathering) clearTimeout(gathering);
      gathering = null;
      change({ form });
    },
    character(character) {
      const { head: head2, body: body2 } = pairFor(character, state);
      change({ head: head2, body: body2 });
    },
    setSpikiness(spikiness) {
      change({ spikiness: unit(spikiness) });
    },
    load(preset) {
      var _a2;
      let asked;
      if (typeof preset === "string") {
        if (!own(presets, preset)) throw new Error(`visi: no preset named "${preset}"`);
        asked = presets[preset];
      } else {
        check(preset, "load()");
        asked = preset;
      }
      const next = pairFor(asked, state);
      if (asked.restingMood !== void 0) next.restingMood = padFor(asked.restingMood);
      if (asked.spikiness !== void 0) next.spikiness = unit(asked.spikiness);
      if (asked.feeling !== void 0) {
        const saved = asked.feeling !== null && typeof asked.feeling === "object" && "until" in asked.feeling ? (_a2 = asked.feeling.until) != null ? _a2 : null : null;
        const until = asked.hold !== void 0 ? Date.now() + asked.hold * 1e3 : saved;
        Object.assign(next, playing(until !== null && until <= Date.now() && asked.hold === void 0 ? null : asked.feeling, until));
      }
      if (asked.form !== void 0) {
        if (gathering) clearTimeout(gathering);
        gathering = null;
        next.form = asked.form;
        if (asked.activity !== void 0) next.activity = asked.activity;
      } else if (asked.activity !== void 0 && asked.activity !== state.activity) Object.assign(next, acting(asked.activity));
      change(next);
    }
  };
  MADE.set(visi, { followPointer: (_c = options.followPointer) != null ? _c : true, feelings, live });
  return visi;
}

// src/core/melt.ts
var STEP = 1 / 120;
var START = -1.25;
var RIPPLE_START = -1.05;
var CLEAR = 0.02;
var HURRY = 8;
var RIPPLE_LATE = 0.1;
var wayFor = (heading, up = 0) => {
  const lean = 0.35 * Math.sin(heading * 1.7);
  const flat2 = Math.sqrt(1 - lean * lean);
  const free = { x: Math.cos(heading) * flat2, y: Math.sin(heading) * flat2, z: lean };
  const bias = Math.abs(up);
  const x = free.x * (1 - bias) + 0.18 * Math.sin(heading) * bias;
  const y = free.y * (1 - bias) + Math.sign(up) * bias;
  const z = free.z * (1 - bias) + 0.1 * bias;
  const size = Math.hypot(x, y, z) || 1;
  return { x: x / size, y: y / size, z: z / size };
};
function newMelt() {
  return {
    amount: 0,
    speed: 0,
    spin: 0,
    spinSpeed: 0,
    spun: false,
    turned: 0,
    wobble: 0,
    wobbleSpeed: 0,
    waves: [
      __spreadProps(__spreadValues({}, wayFor(0.4)), { front: START }),
      __spreadProps(__spreadValues({}, wayFor(0.4)), { front: 99 })
    ],
    heading: 0.4,
    lead: START
  };
}
function settle(value, speed, target, hz, damping, dt) {
  const w = 2 * Math.PI * hz;
  const next = speed + (w * w * (target - value) - 2 * damping * w * speed) * dt;
  return [value + next * dt, next];
}
var smooth2 = (low, high, x) => {
  const t = Math.min(Math.max((x - low) / (high - low), 0), 1);
  return t * t * (3 - 2 * t);
};
var reachOf = (rag, gap) => rag * (0.11 + 1.2 * gap);
function clear(wave, length, rag, gap) {
  const reach = reachOf(rag, gap) + CLEAR;
  return wave.front <= -1 - reach || wave.front >= 1 + 1.1 * length + reach;
}
function spare(melt, length, rag, gap) {
  return clear(melt.waves[1], length, rag, gap) ? 1 : clear(melt.waves[0], length, rag, gap) ? 0 : -1;
}
function rolling(melt, pace, length, up, often, dt, rag = 1, gap = BALL.spikeGap) {
  var _a;
  for (const wave of melt.waves) wave.front += dt * pace * ((_a = wave.fast) != null ? _a : 1);
  melt.lead += dt * pace;
  const setOff = Math.max(BALL.waveGap, 0.55 * length + 0.02) + (1 - often) * 1.8;
  const next = () => {
    melt.heading += 2.4;
    melt.lead = START;
    if (melt.amount >= 1) melt.wobbleSpeed -= BALL.waveKnock;
    return __spreadProps(__spreadValues({}, wayFor(melt.heading, up)), { front: START });
  };
  if (melt.waves[0].fast === void 0 && melt.waves[1].fast === void 0) {
    if (melt.waves[0].front >= setOff) melt.waves = [next(), melt.waves[0]];
  } else if (melt.lead >= setOff) {
    const slot = spare(melt, length, rag, gap);
    if (slot >= 0) melt.waves = [next(), melt.waves[1 - slot]];
  }
}
function rippling(melt, ripple, length, rag, gap, dt) {
  var _a;
  const slot = spare(melt, length, rag, gap);
  if (slot >= 0) {
    if (ripple.wait > 0) return false;
    const way = ripple.across !== 0 ? wayFor(ripple.across > 0 ? 0 : Math.PI) : wayFor(melt.heading, ripple.up);
    melt.waves = [__spreadProps(__spreadValues({}, way), { front: Math.min(RIPPLE_START, -1 - reachOf(rag, gap) - CLEAR), fast: ripple.fast }), melt.waves[1 - slot]];
    return true;
  }
  if (!ripple.begun) return false;
  const leaving = melt.waves[0].front >= melt.waves[1].front ? melt.waves[0] : melt.waves[1];
  const left = 1 + 1.1 * length + reachOf(rag, gap) + CLEAR - leaving.front;
  if (left > HURRY * (ripple.wait + RIPPLE_LATE)) return false;
  leaving.front += Math.min(ripple.wait > 0 ? left * Math.min(1, dt / ripple.wait) : left, HURRY * dt);
  leaving.fast = (_a = leaving.fast) != null ? _a : 1;
  return false;
}
function melting(melt, toBall, held2, still, interest, stir, pace, length, up, often, dt, back = 0.5, rag = 1, gap = BALL.spikeGap) {
  const target = toBall ? 1 : 0;
  if (held2 !== null) {
    melt.amount = held2;
    melt.spin = held2;
    melt.wobble = 0;
  } else if (still) {
    melt.amount = target;
    melt.spin = 0;
    melt.wobble = 0;
    melt.spun = toBall;
  } else {
    if (!toBall && melt.spun) {
      melt.spun = false;
      melt.spin = Math.min(1, Math.max(0, back));
      melt.spinSpeed = 0;
    }
    const steps = Math.max(1, Math.ceil(dt / STEP));
    for (let i = 0; i < steps; i++) {
      const wanted = Math.max(-BALL.pace, Math.min(BALL.pace, (target - melt.amount) * BALL.landing));
      melt.speed += (wanted - melt.speed) * Math.min(1, dt / steps * BALL.ease);
      melt.amount += melt.speed * (dt / steps);
      const turning = Math.max(-BALL.spinPace, Math.min(BALL.spinPace, ((melt.spun ? 0 : target) - melt.spin) * BALL.spinLanding));
      melt.spinSpeed += (turning - melt.spinSpeed) * Math.min(1, dt / steps * BALL.ease);
      melt.spin += melt.spinSpeed * (dt / steps);
      if (!toBall && melt.spin < 0) {
        melt.spin = 0;
        melt.spinSpeed = 0;
      }
      const wobbled = settle(
        melt.wobble,
        melt.wobbleSpeed,
        BALL.wobblePush * melt.speed - BALL.stirPush * Math.min(stir, 4),
        BALL.wobbleHz,
        BALL.wobbleDamping,
        dt / steps
      );
      melt.wobble = wobbled[0];
      melt.wobbleSpeed = wobbled[1];
    }
    if (Math.abs(melt.amount - target) < 15e-4 && Math.abs(melt.speed) < 0.01) {
      melt.amount = target;
      melt.speed = 0;
    }
    if (toBall && !melt.spun && melt.spin > 0.9985) {
      melt.spun = true;
      melt.spin = 0;
      melt.spinSpeed = 0;
    }
  }
  melt.amount = Math.min(Math.max(melt.amount, 0), 1);
  melt.turned = melt.spin * smooth2(0.45, 0.9, melt.amount);
  if (!still) rolling(melt, pace * (1 + 0.6 * interest), length, up, often, dt, rag, gap);
  else {
    melt.waves = [__spreadProps(__spreadValues({}, wayFor(0.4)), { front: 0.15 }), __spreadProps(__spreadValues({}, wayFor(0.4)), { front: 99 })];
    melt.lead = 0.15;
  }
}

// src/core/follow-through.ts
function flowing(flowed, feel, flow, accents, moving) {
  const pace = moving * feel.flowPace * flow * (1 + accentPush(accents));
  flowed.x += pace * feel.flowX;
  flowed.y += pace * feel.flowY;
  flowed.swirl += pace * (0.4 + feel.swirl);
}
function drawnFlow(flowed, layers, out) {
  out.x = flowed.x + layers.flowX;
  out.y = flowed.y + layers.flowY;
  out.swirl = flowed.swirl + layers.swirl;
  return out;
}
function drawnFront(wave, layers) {
  return wave.front + layers.slideX * wave.x + layers.slideY * wave.y;
}
var RIPPLE = { pace: 4, slowest: 0.2, late: 0.12 };
function waveShape(feel, waveLength, spikeSize) {
  return { length: feel.furLength * waveLength / 0.6, rag: feel.furRag, gap: BALL.spikeGap * spikeSize * feel.furFine };
}
function rippleOn(accents, melt, feel, shape, dt) {
  const due = accentRipple(accents);
  if (!due) return;
  const fast = RIPPLE.pace * Math.sqrt(due.speed) / Math.max(feel.furPace, RIPPLE.slowest);
  if (rippling(melt, __spreadProps(__spreadValues({}, due), { fast }), shape.length, shape.rag, shape.gap, dt) || due.wait < -RIPPLE.late) rippleDone(accents);
}

// src/core/framing.ts
function smooth3(from, to, value) {
  const t = Math.max(0, Math.min(1, (value - from) / (to - from)));
  return t * t * (3 - 2 * t);
}
function faceFrame(size, figure, { amount, radius, feel, spikiness }) {
  const half = Math.max(figure.wide, figure.half);
  const shape = smooth3(0.48, 0.9, amount);
  const reach = half / 0.73;
  const frame2 = reach + (radius / 0.66 - reach) * shape;
  const length = feel.sproutTall * Math.sqrt(figure.wide * figure.half) / SPROUT_HEAD;
  const crown = figure.half * feel.headTall + 2 * length + (0.2 + 0.12 * feel.sproutUp) * half;
  const out = smooth3(0.2, 0.8, feel.sprout) * Math.min(1, spikiness / SPROUTS_FULL) * (1 - smooth3(0, 0.3, amount));
  const extra = Math.max(0, crown - reach) * out;
  return { unit: Math.min(size.width, size.height) / (2 * (frame2 + 0.6 * extra)), lift: -0.4 * extra };
}

// src/core/layout.ts
var LAYOUT = { "uRes": 0, "uRange": 2, "uHead": 4, "uDrift": 8, "uEye": 12, "uPill": 16, "uBody": 20, "uBallEye": 24, "uUnit": 26, "uTurn": 28, "uOpen": 32, "uEyeSize": 34, "uEyeForm": 36, "uLids": 40, "uSag": 44, "uFur": 45, "uBlob": 48, "uBlobFat": 100, "uBlobs": 152, "uGlow": 154, "uBreath": 155, "uGaze": 156, "uSway": 158, "uZoom": 159, "uWide": 160, "uTall": 162, "uChin": 163, "uReach": 164, "uClock": 166, "uRamp": 168, "uFlowed": 192, "uFlow": 196, "uPatch": 200, "uPatchColor": 240, "uBall": 280, "uSpin": 281, "uWobble": 282, "uWaveA": 284, "uWaveB": 288, "uRag": 292, "uSpike": 296 };
var FLOATS = 300;

// src/core/gl.ts
function createProgram(gl) {
  const { uniforms, table } = gl;
  return {
    set(name, x, y, z, w) {
      const at = LAYOUT[name];
      if (at === void 0) return;
      uniforms[at] = x;
      if (y !== void 0) uniforms[at + 1] = y;
      if (z !== void 0) uniforms[at + 2] = z;
      if (w !== void 0) uniforms[at + 3] = w;
    },
    setList(name, size, values) {
      const at = LAYOUT[name];
      for (let i = 0, to = at; i < values.length; i += size, to += 4) for (let part = 0; part < size; part++) uniforms[to + part] = values[i + part];
    },
    table: (_name, _unit, width, height, bytes) => table(width, height, bytes.buffer)
  };
}

// src/core/attention.ts
var clamp2 = (value, low, high) => Math.min(high, Math.max(low, value));
var STEP2 = 1 / 120;
function unitPx({ width, height }) {
  return Math.min(height * FIT.height, width * FIT.width);
}
function headCentre(size, lift) {
  return { x: size.width / 2, y: size.height / 2 - lift * unitPx(size) };
}
function seenFrom(pointer, size, lift) {
  if (!pointer) return null;
  const centre = headCentre(size, lift);
  const reach = Math.max(1, size.width, size.height) / 2;
  return {
    x: clamp2((pointer.x - centre.x) / reach, -1, 1),
    y: clamp2((centre.y - pointer.y) / reach, -1, 1)
  };
}
function towards(point, size, lift) {
  const centre = headCentre(size, lift);
  const x = point.x - centre.x;
  const y = centre.y - point.y;
  const reach = Math.max(size.width / 2, size.height / 2, Math.abs(x), Math.abs(y), 1);
  return { x: x / reach, y: y / reach };
}
function approach(from, to, dt, rate) {
  return to + (from - to) * Math.exp(-dt * rate);
}
function spring(value, speed, target, { hz, damping }, pace, dt) {
  const w = 2 * Math.PI * hz * pace;
  const nextSpeed = speed + (w * w * (target - value) - 2 * damping * w * speed) * dt;
  return [value + nextSpeed * dt, nextSpeed];
}
function springVec(value, speed, target, how, pace, dt) {
  const w = 2 * Math.PI * how.hz * pace;
  const ww = w * w;
  const dw2 = 2 * how.damping * w;
  const sx = speed.x + (ww * (target.x - value.x) - dw2 * speed.x) * dt;
  const sy = speed.y + (ww * (target.y - value.y) - dw2 * speed.y) * dt;
  value.x += sx * dt;
  speed.x = sx;
  value.y += sy * dt;
  speed.y = sy;
}
function newMind() {
  return {
    seen: null,
    drift: { x: 0, y: 0 },
    interest: 0,
    focus: { x: 0, y: 0 },
    head: { x: 0, y: 0 },
    headSpeed: { x: 0, y: 0 },
    gaze: { x: 0, y: 0 },
    gazeSpeed: { x: 0, y: 0 },
    body: { x: 0, y: 0 },
    bodySpeed: { x: 0, y: 0 },
    tilt: 0,
    openLeft: 1,
    openRight: 1
  };
}
var TICK_WANT = { x: 0, y: 0 };
var TICK_TARGET = { x: 0, y: 0 };
var TICK_LOOK = { x: 0, y: 0 };
function tick(mind, seen, t, lids, pace, dt, target) {
  let mx = 0, my = 0;
  if (seen && mind.seen) {
    mx = (seen.x - mind.seen.x) / dt;
    my = (seen.y - mind.seen.y) / dt;
  }
  mind.drift.x = approach(mind.drift.x, mx, dt, 18);
  mind.drift.y = approach(mind.drift.y, my, dt, 18);
  if (seen) {
    if (!mind.seen) mind.seen = { x: seen.x, y: seen.y };
    else {
      mind.seen.x = seen.x;
      mind.seen.y = seen.y;
    }
  } else {
    mind.seen = null;
  }
  const speed = Math.min(Math.hypot(mind.drift.x, mind.drift.y), 3);
  const floor = seen || target ? t.rest : 0;
  mind.interest += (t.notice * speed * (1 - mind.interest) - t.bore * (mind.interest - floor)) * dt;
  mind.interest = clamp2(mind.interest, 0, 1);
  const held2 = clamp2(mind.interest / 0.3, 0, 1);
  let wx = 0, wy = 0;
  if (target != null) {
    wx = target.x;
    wy = target.y;
  } else if (seen) {
    wx = (seen.x + mind.drift.x * t.lead) * held2;
    wy = (seen.y + mind.drift.y * t.lead) * held2;
  }
  const rate = t.focusRate * pace * (target ? 2 : 0.2 + mind.interest);
  mind.focus.x = approach(mind.focus.x, clamp2(wx, -1.2, 1.2), dt, rate);
  mind.focus.y = approach(mind.focus.y, clamp2(wy, -1.2, 1.2), dt, rate);
  TICK_TARGET.x = mind.focus.x * t.head.gain;
  TICK_TARGET.y = mind.focus.y * t.head.gain;
  springVec(mind.head, mind.headSpeed, TICK_TARGET, t.head, pace, dt);
  TICK_TARGET.x = mind.focus.x * t.body.gain;
  TICK_TARGET.y = mind.focus.y * t.body.gain;
  springVec(mind.body, mind.bodySpeed, TICK_TARGET, t.body, pace, dt);
  TICK_LOOK.x = clamp2((mind.focus.x - mind.head.x) * 2.2, -1, 1);
  TICK_LOOK.y = clamp2((mind.focus.y - mind.head.y) * 2.2, -1, 1);
  springVec(mind.gaze, mind.gazeSpeed, TICK_LOOK, t.eyes, pace, dt);
  mind.tilt = approach(mind.tilt, t.tilt * mind.interest * clamp2(mind.focus.x * 3, -1, 1), dt, 3 * pace);
  mind.openLeft = approach(mind.openLeft, lids[0], dt, lids[0] < mind.openLeft ? EYE_SPEED.shut : EYE_SPEED.open);
  mind.openRight = approach(mind.openRight, lids[1], dt, lids[1] < mind.openRight ? EYE_SPEED.shut : EYE_SPEED.open);
}
function think(mind, seen, temperament, lids, pace, dt, target = null) {
  if (dt <= 0) return;
  const steps = Math.max(1, Math.ceil(dt / STEP2));
  for (let i = 0; i < steps; i++) tick(mind, target ? null : seen, temperament, lids, pace, dt / steps, target);
}
function newBlinker(now, gap, random = Math.random) {
  return { next: now + gap[0] + random() * (gap[1] - gap[0]), until: 0 };
}
function blinkNow(blinker, now, gap) {
  blinker.until = now + BLINK_LENGTH;
  blinker.next = Math.max(blinker.next, now + gap[0]);
}
function blinking(blinker, now, gap, random = Math.random) {
  if (blinker.next - now > gap[1]) blinker.next = newBlinker(now, gap, random).next;
  if (now >= blinker.next) {
    blinker.until = now + BLINK_LENGTH;
    blinker.next = newBlinker(now, gap, random).next;
  }
  return now < blinker.until;
}

// src/core/shader/colour-glsl.ts
var RAMP_STOPS = HEAD_RAMP.length;
var PATCH_COUNT = BODY_PATCHES.length;
var COLOUR = (
  /* glsl */
  `
uniform vec3 uRamp[${RAMP_STOPS}];
uniform float uSlide;    // how far the head's bands are pushed by the flow, as a share of the ramp
uniform vec3 uFlowed;    // how far the colours have travelled across, up, and round
uniform vec3 uFlow;      // which way they travel, as a direction, and how hard they swirl
uniform vec4 uPatch[${PATCH_COUNT}];      // x, y, radius, unused
uniform vec3 uPatchColor[${PATCH_COUNT}];

// A point along the head's ramp, 0 at the crown and 1 at the chin.
vec3 rampAt(float along) {
  float t = clamp(along, 0.0, 1.0) * float(${RAMP_STOPS - 1});
  vec3 color = uRamp[0];
  for (int i = 1; i < ${RAMP_STOPS}; i++) {
    color = mix(color, uRamp[i], clamp(t - float(i) + 1.0, 0.0, 1.0));
  }
  return color;
}

// Where on the ramp a point of the head sits. local.y runs from -1 at the chin
// to 1 at the crown. rim is 0 facing the viewer and 1 at the outline.
float rampPlace(vec3 local, float rim) {
  // The outline reads a little further up the ramp, so the bands curve with the head.
  // The colours never sit still. They are twisted round the middle of the head
  // by the feeling's swirl, and ripples of colour travel the way it flows.
  float twist = uFlow.z * 0.9 * sin(uFlowed.z * 1.7 - 2.4 * length(local.xy));
  float c = cos(twist), s = sin(twist);
  vec2 at = vec2(c * local.x - s * local.y, s * local.x + c * local.y);
  float slide = uSlide * (uFlow.x * sin(3.2 * at.x - 3.0 * uFlowed.x + 1.3 * at.y)
    + uFlow.y * sin(3.2 * at.y - 3.0 * uFlowed.y + 1.1 * at.x)
    + 0.35 * sin(uFlowed.z * 1.3 + 2.0 * at.x));
  return (1.0 - at.y) * 0.5 - 0.1 * rim * rim + slide;
}

vec3 headColour(vec3 local, float rim) {
  vec3 color = rampAt(rampPlace(local, rim));
  // The chin's colour runs up the jaw line.
  float jaw = 0.8 * rim * rim * rim * smoothstep(0.1, -0.8, local.y);
  return mix(color, uRamp[${RAMP_STOPS - 1}], jaw);
}

// p is in figure units, with the head's centre at the origin.
vec3 bodyColour(vec2 p) {
  vec3 sum = vec3(0.0);
  float total = 0.0;
  for (int i = 0; i < ${PATCH_COUNT}; i++) {
    vec2 d = p - uPatch[i].xy;
    float w = exp(-dot(d, d) / (uPatch[i].z * uPatch[i].z));
    sum += uPatchColor[i] * w;
    total += w;
  }
  return sum / max(total, 1e-5);
}
`
);

// src/core/sprouts.ts
var BLOBS = 13;
var SPRING = {
  /** Round the head's outline. */
  place: { hz: 1.25, damping: 0.42 },
  /** Which way it points. */
  aim: { hz: 3.4, damping: 0.35 },
  /** How long it is. */
  length: { hz: 3.8, damping: 0.32 }
};
var WIDTH_RATE = 9;
var TRAIL = 0.13;
var ROW_MOST = 3;
var LEAST = 0.01;
var OUT_FROM = 0.2;
var OUT_BY = 0.8;
function newSprouts() {
  return { blobs: Array.from({ length: BLOBS }, () => ({ place: 0, placeSpeed: 0, aim: 0, aimSpeed: 0, length: 0, lengthSpeed: 0, root: 0, tip: 0 })) };
}
var fract = (v) => v - Math.floor(v);
var hash = (a, b) => fract(Math.sin(a * 127.1 + b * 311.7) * 43758.5453);
var smooth4 = (from, to, v) => {
  const t = Math.min(1, Math.max(0, (v - from) / (to - from)));
  return t * t * (3 - 2 * t);
};
var mix2 = (a, b, t) => a + (b - a) * t;
var wrapped = (angle) => angle - 2 * Math.PI * Math.round(angle / (2 * Math.PI));
function ovalFor(figure, wide, tall) {
  const top = figure.pivot + (figure.half - figure.pivot) * tall;
  const bottom = figure.pivot - (figure.half + figure.pivot) * tall;
  const inset = INSET * figure.half;
  return { top, x: OVAL_WIDE * figure.wide * wide, y: 0.5 * (top - bottom) - inset, middle: 0.5 * (top + bottom), inset };
}
var sizeOf = (figure) => Math.sqrt(figure.wide * figure.half) / SPROUT_HEAD;
function rootAt(figure, oval, place) {
  const pull = pullAt(figure, place);
  return { x: Math.sin(place) * oval.x * pull, y: oval.middle + Math.cos(place) * oval.y * pull };
}
function placeAbove(figure, oval, x) {
  const side = Math.sign(x);
  const plain = Math.asin(Math.max(-0.99, Math.min(0.99, x / oval.x)));
  if (pullAt(figure, plain) >= 1) return plain;
  let low = 0;
  let high = Math.PI / 2;
  for (let step = 0; step < 20; step++) {
    const middle = 0.5 * (low + high);
    if (rootAt(figure, oval, middle).x < Math.abs(x)) low = middle;
    else high = middle;
  }
  return side * 0.5 * (low + high);
}
function rowFor(to, clock, figure, wide, tall, out) {
  const count = Math.max(1, Math.round(to.sproutCount));
  const oval = ovalFor(figure, wide, tall);
  const size = sizeOf(figure);
  const half = figure.wide * wide;
  const reach = Math.min(to.sproutSpread * half, 0.97 * rootAt(figure, oval, Math.PI / 2).x * count / Math.max(count - 1, 1));
  const pitch = 2 * reach / count;
  const beat = clock * to.sproutBeat;
  const row = [];
  for (let k = 0; k < count; k++) {
    const n = k - 0.5 * (count - 1);
    const x = n * pitch;
    const place = placeAbove(figure, oval, x);
    const rootY = rootAt(figure, oval, place).y;
    const skin = figure.pivot + (crownAt(figure, Math.abs(x) / wide) - figure.pivot) * tall;
    const flare = 0.5 + 0.5 * Math.sin(beat * 0.6 - Math.abs(n) * 0.9);
    const flick = 0.5 * flare * flare * flare + 0.3 * Math.sin(beat * 1.3 + n * 2.4) + 0.2 * Math.sin(beat * 2.9 + n * 5.1);
    const high = to.sproutTall * size * (1 + flick);
    const tipY = skin + Math.min(Math.max(oval.top + high - skin, 0), ROW_MOST * high) * out;
    const length = Math.max(tipY - rootY, 0);
    const root = Math.min(to.sproutFat * size, 0.48 * pitch) * Math.min(length / Math.max(tipY - skin, 4e-3), 4);
    row.push({ place, aim: -place + 0.1 * Math.sin(beat * 0.5 + n * 1.7), length, root, tip: 0 });
  }
  return row;
}
function fanFor(to, clock, figure, out) {
  const count = Math.max(1, Math.min(BLOBS, Math.round(to.sproutCount)));
  const beat = clock * to.sproutBeat;
  const size = sizeOf(figure);
  const slim = Math.pow(out, 0.75);
  const fan = [];
  for (let k = 0; k < count; k++) {
    const n = k - 0.5 * (count - 1);
    const tick2 = beat * 0.33 + n * 0.37 + 0.6 * Math.sin(beat * 0.11 + n);
    const jerk = mix2(hash(Math.floor(tick2), n + 9), hash(Math.floor(tick2) + 1, n + 9), smooth4(0, 0.18, fract(tick2)));
    const quiver = mix2(Math.sin(beat + n * 2.1), 2 * jerk - 1, to.sproutJolt);
    const lean = mix2(0.12 * Math.sin(beat * 0.5 + n * 1.9), 0.5 * (hash(Math.floor(tick2 + 0.4), n + 31) - 0.5), to.sproutJolt);
    const place = to.sproutAt + n * to.sproutSpread;
    const way = to.sproutAt + n * to.sproutSpread * 1.25 + lean;
    const heading = Math.atan2(Math.sin(way) + 0.9 * to.sproutDroop, Math.cos(way) - 0.7 * to.sproutDroop);
    const length = to.sproutTall * size * out * (0.85 + 0.25 * Math.sin(n * 4.1 + 1)) * (1 + mix2(0.1, 0.55, to.sproutJolt) * quiver) + INSET * figure.half;
    fan.push({ place: wrapped(place), aim: wrapped(heading - place), length, root: to.sproutFat * size * slim, tip: to.sproutBud * size * slim });
  }
  return fan;
}
function wantedFor(to, clock, figure, wide, tall, out) {
  const shapes = (to.sproutUp >= 0.5 ? rowFor(to, clock, figure, wide, tall, out) : fanFor(to, clock, figure, out)).sort((a, b) => a.place - b.place);
  const round = [];
  const under = shapes.filter((shape) => Math.abs(shape.place) > Math.PI - 0.05);
  for (const shape of under) round.push(__spreadProps(__spreadValues({}, shape), { place: -Math.PI }));
  for (const shape of shapes) if (!under.includes(shape)) round.push(shape);
  for (const shape of under) round.push(__spreadProps(__spreadValues({}, shape), { place: Math.PI }));
  return Array.from({ length: BLOBS }, (_, i) => round[Math.min(round.length - 1, Math.floor((i + 0.5) / BLOBS * round.length))]);
}
function sprung2(value, speed, to, hz, damping, dt) {
  const w = 2 * Math.PI * hz;
  const next = speed + (w * w * (to - value) - 2 * damping * w * speed) * dt;
  return [value + next * dt, next];
}
function sprouting(sprouts, to, clock, figure, wide, tall, grow, still, dt) {
  const amount = smooth4(OUT_FROM, OUT_BY, to.sprout) * Math.min(1, Math.max(0, grow));
  const out = amount > LEAST;
  if (!out && sprouts.blobs.every((blob) => blob.length === 0 && blob.lengthSpeed === 0)) return;
  const wanted = out ? wantedFor(to, clock, figure, wide, tall, amount) : null;
  const steps = still ? 1 : Math.max(1, Math.ceil(dt * 120));
  const step = dt / steps;
  sprouts.blobs.forEach((blob, i) => {
    const want = wanted ? wanted[i] : { place: blob.place, aim: blob.aim, length: 0, root: blob.root, tip: blob.tip };
    if (still || blob.length < 4e-3 && blob.lengthSpeed <= 0 && out) {
      blob.place = want.place;
      blob.aim = want.aim;
      blob.root = want.root;
      blob.tip = want.tip;
      blob.placeSpeed = blob.aimSpeed = 0;
      if (still) {
        blob.length = want.length;
        blob.lengthSpeed = 0;
        return;
      }
    }
    const own2 = 1 + 0.22 * Math.sin(i * 2.4 + 1);
    for (let s = 0; s < steps; s++) {
      const place = sprung2(blob.place, blob.placeSpeed, want.place, SPRING.place.hz * own2, SPRING.place.damping, step);
      const aim = sprung2(blob.aim, blob.aimSpeed, want.aim, SPRING.aim.hz * own2, SPRING.aim.damping, step);
      const length = sprung2(blob.length, blob.lengthSpeed, want.length, SPRING.length.hz * own2, SPRING.length.damping, step);
      blob.place = place[0];
      blob.placeSpeed = place[1];
      blob.aim = aim[0];
      blob.aimSpeed = aim[1];
      blob.length = length[0];
      blob.lengthSpeed = length[1];
      if (blob.length < 0 || !out && blob.length < 1e-5) {
        blob.length = 0;
        blob.lengthSpeed = 0;
      }
    }
    const keep = Math.exp(-dt * WIDTH_RATE);
    blob.root = want.root + (blob.root - want.root) * keep;
    blob.tip = want.tip + (blob.tip - want.tip) * keep;
  });
}
function sproutsOut(sprouts, figure, turn, wide, tall, shrink, ends, fat) {
  if (sprouts.blobs.every((blob) => blob.length === 0)) return -1;
  const oval = ovalFor(figure, wide, tall);
  const cy = Math.cos(turn[0]);
  const sy = -Math.sin(turn[0]);
  const cp = Math.cos(turn[1]);
  const sp = -Math.sin(turn[1]);
  const cr = Math.cos(turn[2]);
  const sr = Math.sin(turn[2]);
  const xx = cr * cy;
  const xy = -cr * sy * sp - sr * cp;
  const yx = sr * cy;
  const yy = -sr * sy * sp + cr * cp;
  const onScreen = (x, y, at) => {
    ends[at] = x * xx + (y - figure.pivot) * yx;
    ends[at + 1] = x * xy + (y - figure.pivot) * yy + figure.pivot;
  };
  let running = 0;
  let longest = 0;
  sprouts.blobs.forEach((blob, i) => {
    const length = blob.length * shrink;
    const { x: rootX, y: rootY } = rootAt(figure, oval, blob.place);
    const way = blob.place + blob.aim - Math.max(-1.1, Math.min(1.1, TRAIL * blob.placeSpeed));
    onScreen(rootX, rootY, i * 4);
    onScreen(rootX + Math.sin(way) * length, rootY + Math.cos(way) * length, i * 4 + 2);
    const speed = Math.min(1, Math.abs(blob.placeSpeed) / 4);
    const there = Math.min(1, length / oval.inset);
    fat[i * 2] = blob.root * there;
    fat[i * 2 + 1] = (blob.tip + 0.012 * speed * Math.min(1, Math.max(0, length - oval.inset) / 0.03)) * there;
    running = Math.max(running, speed);
    longest = Math.max(longest, length);
  });
  return longest > 2e-3 ? running : -1;
}

// src/core/temperaments.ts
var CAT = {
  notice: 9,
  bore: 0.9,
  rest: 0.45,
  lead: 0.07,
  focusRate: 22,
  eyes: { hz: 5, damping: 0.95 },
  head: { hz: 2.4, damping: 0.9, gain: 1 },
  body: { hz: 1.3, damping: 0.95, gain: 0.45 },
  tilt: 0.1,
  blinkGap: [1.4, 3.6],
  leanIn: 0.35
};

// src/core/render.ts
var samePoint = (a, b) => a.pleasure === b.pleasure && a.arousal === b.arousal && a.dominance === b.dominance;
var smooth5 = (t) => t * t * (3 - 2 * t);
var clamp01 = (v) => Math.min(1, Math.max(0, v));
function elementTarget(element, canvas, size, lift) {
  var _a;
  if (!(element == null ? void 0 : element.isConnected) || ((_a = element.checkVisibility) == null ? void 0 : _a.call(element, { checkVisibilityCSS: true, checkOpacity: true })) === false) return null;
  const box = element.getBoundingClientRect();
  const view = canvas.getBoundingClientRect();
  if (!box.width || !box.height || !view.width || !view.height) return null;
  return towards({
    x: (box.left + box.width / 2 - view.left) * size.width / view.width,
    y: (box.top + box.height / 2 - view.top) * size.height / view.height
  }, size, lift);
}
function motionAt(wanted, settleAt) {
  if (settleAt == null) return wanted;
  const elapsed = Date.now() - settleAt;
  if (elapsed <= 0) return wanted;
  const amount = 1 - 0.92 * smooth5(clamp01(elapsed / 2e3));
  return __spreadProps(__spreadValues({}, wanted), { bounce: wanted.bounce * amount, tremble: wanted.tremble * amount, dart: wanted.dart * amount });
}
function mount(canvas, visi, options = {}) {
  var _a, _b, _c;
  const gl = canvas.getContext("webgl", { antialias: false, premultipliedAlpha: true });
  if (!gl) throw new Error("visi: WebGL is not available");
  const program = createProgram(gl);
  const made = madeOf(visi);
  const follows = (_a = made == null ? void 0 : made.followPointer) != null ? _a : true;
  const shown3 = (_b = made == null ? void 0 : made.feelings) != null ? _b : FEELINGS;
  if (shown3.calm.ramp.length !== RAMP_STOPS * 3 || shown3.calm.body.length !== PATCH_COUNT * 3) throw new Error("visi: a feeling's colours do not match the shader");
  gl.clearColor(0, 0, 0, 0);
  let live = options;
  let pointer = null;
  const onMove = (event) => {
    const box = canvas.getBoundingClientRect();
    pointer = { x: event.clientX - box.left, y: event.clientY - box.top };
  };
  const onLeave = () => {
    pointer = null;
  };
  const onUp = (event) => {
    if (event.pointerType !== "mouse") pointer = null;
  };
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerdown", onMove);
  window.addEventListener("pointerup", onUp);
  document.documentElement.addEventListener("pointerleave", onLeave);
  window.addEventListener("blur", onLeave);
  const accents = newAccents();
  const asked = [];
  const waiting = [];
  let lastTurn = made == null ? void 0 : made.live.turn;
  const syncAccents = () => {
    if (lastTurn === (made == null ? void 0 : made.live.turn)) return;
    lastTurn = made == null ? void 0 : made.live.turn;
    asked.length = 0;
    waiting.length = 0;
    calmAccents(accents);
  };
  const onAsked = (ask) => {
    syncAccents();
    asked.push(ask);
  };
  made == null ? void 0 : made.live.asked.add(onAsked);
  let pair = { head: visi.state.head, body: visi.state.body };
  let feelings = feelingsFor(shown3, HEADS[pair.head].feelings);
  let figure = figureFor(pair);
  let from = figure;
  let to = figure;
  let morph = 1;
  const bytes = new Uint8Array(SAMPLES * 3 * 4);
  let ranges = tableFor(figure, bytes);
  program.table("uOutline", 0, ranges.width, ranges.height, ranges.bytes);
  let point = (_c = visi.state.feeling) != null ? _c : visi.state.restingMood;
  const wanted = feelingAt(point, copyFeeling(FEELINGS.calm), feelings);
  const base = copyFeeling(motionAt(wanted, made == null ? void 0 : made.live.settleAt));
  const activity = __spreadValues({}, ACTIVITY_VALUES[visi.state.activity]);
  const feel = copyFeeling(wanted);
  const drawn = copyFeeling(feel);
  let pop = 0;
  let popSpeed = 0;
  const ramp = [];
  const body2 = [];
  const patches = new Array(PATCH_COUNT * 4).fill(0);
  const flowed = { x: 0, y: 0, swirl: 0 };
  const layers = newLayers();
  const flowDrawn = { x: 0, y: 0, swirl: 0 };
  const sprouts = newSprouts();
  const blobEnds = new Array(BLOBS * 4).fill(0);
  const blobFat = new Array(BLOBS * 2).fill(0);
  let mind = newMind();
  const melt = newMelt();
  const blinker = newBlinker(0, CAT.blinkGap);
  let raf = 0;
  let last = 0;
  let clock = 0;
  const sizeObj = { width: 0, height: 0 };
  const lidsOpen = [1, 1];
  const lidsShut = [0, 0];
  const turnArr = [0, 0, 0];
  const step = (dt) => {
    var _a2, _b2, _c2, _d, _e;
    const state = visi.state;
    const still = (_a2 = live.still) != null ? _a2 : false;
    const target = live.target;
    const face = live.framing === "face";
    const p = live.params ? __spreadValues(__spreadValues({}, DEFAULTS), live.params) : DEFAULTS;
    syncAccents();
    const speaking = state.activity === "speaking";
    const whole = state.form === "figure" && melt.amount < 0.02;
    if (still) {
      restAccents(accents);
      waiting.length = 0;
    } else {
      if (!whole) {
        calmAccents(accents);
        waiting.length = 0;
      } else if (speaking || state.activity === "listening") {
        dueAccents(accents, waiting, point, dt);
        for (const call of asked) {
          const kind = call.which === "any" ? pickAccent(accents) : call.which;
          askAccent(accents, waiting, kind, point, call.lead, call.options);
        }
      }
      const talking = speaking && whole;
      voicing(accents, talking ? made ? made.live.voice : null : 0, accentFeel(point).size);
      accenting(accents, dt);
    }
    asked.length = 0;
    const paused = accentPause(accents);
    const moving = dt * (1 - paused);
    if (!still) clock += moving;
    sizeObj.width = canvas.clientWidth;
    sizeObj.height = canvas.clientHeight;
    const size = sizeObj;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.round(size.width * dpr);
    const height = Math.round(size.height * dpr);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
      gl.viewport(0, 0, width, height);
    }
    if (state.head !== pair.head || state.body !== pair.body) {
      pair = { head: state.head, body: state.body };
      from = figure;
      to = figureFor(pair);
      morph = 0;
      feelings = feelingsFor(shown3, HEADS[pair.head].feelings);
      feelingAt(point, wanted, feelings);
    }
    if (morph < 1) {
      morph = still ? 1 : Math.min(1, morph + dt / MORPH_TIME);
      figure = morph >= 1 ? to : mixFigures(from, to, smooth5(morph));
      ranges = tableFor(figure, bytes);
      program.table("uOutline", 0, ranges.width, ranges.height, ranges.bytes);
    }
    const temperament = CAT;
    const ref = target && "current" in target;
    const lift = face ? 0 : HEAD_LIFT;
    const look = ref ? elementTarget(target.current, canvas, size, lift) : target;
    if (still || look && !ref) {
      mind = newMind();
      if (look && Number.isFinite(look.x) && Number.isFinite(look.y)) {
        const x = Math.min(1, Math.max(-1, look.x));
        const y = Math.min(1, Math.max(-1, look.y));
        mind.focus = { x, y };
        mind.head = { x, y };
        mind.body = { x: x * temperament.body.gain, y: y * temperament.body.gain };
      }
    } else {
      if (accentBlink(accents)) blinkNow(blinker, clock, temperament.blinkGap);
      const shut = blinking(blinker, clock, temperament.blinkGap);
      think(mind, follows ? seenFrom(pointer, size, lift) : null, temperament, shut ? lidsShut : lidsOpen, PACE, dt, look);
    }
    const range = figure.turn * Math.PI / 180;
    const headX = accentTurn(accents, mind.head.x);
    const yaw = headX * range;
    const over = (_b2 = made == null ? void 0 : made.live.over) != null ? _b2 : EASED.over;
    const next = (_c2 = state.feeling) != null ? _c2 : state.restingMood;
    const moved = !samePoint(next, point);
    if (moved) {
      const far = Math.hypot(next.pleasure - point.pleasure, next.arousal - point.arousal, next.dominance - point.dominance);
      point = next;
      feelingAt(point, wanted, feelings);
      if (!still) popSpeed += POP.kick * wanted.pop * Math.min(1, far / POP_REACH) * Math.min(1, POP_FULL / over);
    }
    const layer = ACTIVITY_VALUES[state.activity];
    const goal = motionAt(wanted, made == null ? void 0 : made.live.settleAt);
    if (still) {
      settleFeeling(base, goal);
      settleNumbers(activity, layer);
      pop = 0;
      popSpeed = 0;
    } else {
      feelEased(base, goal, dt, over);
      easeNumbers(activity, layer, dt, EASED.over);
      if (pop !== 0 || popSpeed !== 0) {
        const w = 2 * Math.PI * POP.hz;
        const steps = Math.max(1, Math.ceil(dt * 120));
        const stepDt = dt / steps;
        for (let i = 0; i < steps; i++) {
          popSpeed += (-w * w * pop - 2 * POP.damping * w * popSpeed) * stepDt;
          pop += popSpeed * stepDt;
        }
        if (Math.abs(pop) < 1e-5 && Math.abs(popSpeed) < 1e-4) {
          pop = 0;
          popSpeed = 0;
        }
      }
    }
    layered(base, activity, feel);
    if (!still) flowing(flowed, feel, p.flow, accents, moving);
    accented(feel, accents, drawn);
    accentLayers(accents, layers);
    drawnFlow(flowed, layers, flowDrawn);
    const bounce = feel.bounce * Math.abs(Math.sin(clock * 5.2));
    const tremble = feel.tremble * Math.sin(clock * 41) * (0.6 + 0.4 * Math.sin(clock * 7.3));
    const dart = feel.dart * Math.tanh(5 * Math.sin(clock * 2.3)) * (0.75 + 0.25 * Math.sin(clock * 0.9));
    const stretch2 = Math.exp(0.16 * pop + 0.05 * bounce);
    program.set("uRes", width, height);
    program.set("uRange", ranges.headRange, ranges.bodyRange);
    program.set("uHead", figure.wide, figure.half, figure.pivot, figure.depth);
    program.set("uDrift", figure.drift * figure.wide);
    program.set("uBody", figure.top, figure.base, figure.neck, figure.widest);
    turnArr[0] = yaw;
    turnArr[1] = mind.head.y * range * 0.6 - drawn.nod;
    turnArr[2] = mind.tilt + drawn.roll;
    program.set("uTurn", turnArr[0], turnArr[1], turnArr[2]);
    const turn = turnArr;
    program.set("uOpen", mind.openLeft, mind.openRight);
    const gazeX = (mind.gaze.x + drawn.gazeX + dart) * GAZE_REACH.x * figure.wide;
    const gazeY = (mind.gaze.y + drawn.gazeY + 0.3 * dart) * GAZE_REACH.y * figure.half;
    program.set("uGaze", gazeX, gazeY);
    program.set("uSway", mind.body.x * BODY_SWAY + accentSway(accents));
    program.set("uReach", headX * HEAD_REACH.x + 35e-4 * tremble, mind.head.y * HEAD_REACH.y + drawn.lift + 0.016 * bounce + 0.02 * pop);
    program.set("uZoom", 1 + LEAN_ZOOM * temperament.leanIn * mind.interest + drawn.lean);
    const eyes = figure.eyes;
    const widest = drawn.eyeSize * drawn.eyeWide * (1 + Math.max(drawn.uneven, 0));
    program.set("uEye", eyes.x, eyes.y, eyes.halfWide, eyes.halfTall);
    program.set("uPill", eyes.pill);
    program.set("uEyeSize", drawn.eyeSize * Math.min(1, eyeRoom(figure, Math.abs(gazeX)) / Math.max(widest, 1e-3)));
    program.set("uEyeForm", drawn.eyeWide, drawn.eyeTall, (eyes.swing * drawn.eyeTilt - eyes.tilt) * Math.PI / 180, drawn.uneven);
    program.set("uLids", drawn.lidTop, drawn.lidTopLean, drawn.lidBottom, drawn.lidBottomLean);
    const spikiness = clamp01(state.spikiness);
    const paling = Math.min(1, spikiness / PALING_FULL);
    program.set("uFur", FUR_HEIGHT * p.fur * feel.fur * spikiness * layers.fur);
    program.set("uShow", paling, paling);
    program.set("uRag", feel.furRag);
    const headWide = feel.headWide / Math.sqrt(stretch2);
    const headTall = feel.headTall * stretch2;
    program.set("uWide", headWide, feel.shoulders);
    program.set("uChin", clamp01((p.chin + feel.chin - CHIN_DRAWN) / (1 - CHIN_DRAWN)));
    program.set("uTall", headTall);
    program.set("uSag", drawn.sag - 0.012 * bounce);
    program.set("uFlowed", flowDrawn.x, flowDrawn.y, flowDrawn.swirl);
    const flowSize = Math.hypot(feel.flowX, feel.flowY) || 1;
    program.set("uFlow", feel.flowX / flowSize, feel.flowY / flowSize, feel.swirl);
    program.setList("uRamp", 3, drifting(feel.ramp, clock, DRIFT.swing, ramp, feel.hue));
    program.setList("uPatchColor", 3, drifting(feel.body, clock + 40, DRIFT.swing, body2, feel.hue));
    const patchSize = Math.sqrt(Math.min(1.2, figure.widest / PATCH_BODY));
    for (let i = 0; i < BODY_PATCHES.length; i++) {
      const patch = BODY_PATCHES[i];
      patches[i * 4] = patch.x * figure.widest + DRIFT.wander * Math.sin(flowDrawn.x * 1.3 + flowDrawn.swirl * 0.8 + i * 2.1);
      patches[i * 4 + 1] = figure.top - patch.depth + DRIFT.wander * Math.sin(flowDrawn.y * 1.3 + flowDrawn.swirl * 0.8 + i * 1.7 + 1.57);
      patches[i * 4 + 2] = patch.radius * patchSize;
    }
    program.setList("uPatch", 4, patches);
    program.set("uSlide", DRIFT.slide);
    program.set("uGlow", p.glow * feel.glow);
    program.set("uSoft", p.soft);
    program.set("uBreath", Math.sin(clock * 1.3));
    const stir = Math.hypot(mind.headSpeed.x, mind.headSpeed.y);
    const shape = waveShape(feel, p.waveLength, p.spikeSize);
    const waveLength = shape.length;
    melting(melt, state.form === "ball", null, still, mind.interest, stir, feel.furPace * (1 - paused), waveLength, feel.furUp, feel.furOften, dt, p.spins > 0 ? 1 / p.spins : 0, shape.rag, shape.gap);
    if (!still) rippleOn(accents, melt, feel, shape, dt);
    const radius = BALL.radius * p.ballSize;
    const [wave, leaving] = melt.waves;
    program.set("uBall", melt.amount);
    sprouting(sprouts, wanted, clock, figure, headWide, headTall, Math.min(1, spikiness / SPROUTS_FULL), still, dt);
    const drawnIn = Math.min(1, Math.max(0, melt.amount / 0.3));
    const running = sproutsOut(sprouts, figure, turn, headWide, headTall, 1 - drawnIn * drawnIn * (3 - 2 * drawnIn), blobEnds, blobFat);
    const framing = face ? faceFrame(size, figure, { amount: melt.amount, radius, feel, spikiness }) : null;
    program.set("uFace", face ? 1 : 0);
    program.set("uUnit", ((_d = framing == null ? void 0 : framing.unit) != null ? _d : unitPx(size)) * dpr);
    program.set("uLift", (_e = framing == null ? void 0 : framing.lift) != null ? _e : HEAD_LIFT);
    program.setList("uBlob", 4, blobEnds);
    program.setList("uBlobFat", 2, blobFat);
    program.set("uBlobs", running < 0 ? 0 : 1, 3e-3 + 0.02 * Math.max(running, 0));
    program.set("uSpin", melt.turned * p.spins * 2 * Math.PI);
    program.set("uBallR", radius);
    const ballEye = Math.min(1, BALL.eyeReach * radius / (eyes.x + eyes.halfWide), BALL.eyeReach * radius / (BALL.eyeRise * radius + eyes.halfTall));
    const ballEyeY = Math.min(BALL.eyeRise * radius, Math.max(-BALL.eyeRise * radius, eyes.y * ballEye));
    program.set("uBallEye", ballEye, ballEyeY / ballEye);
    program.set("uWobble", melt.wobble);
    program.set("uClock", clock);
    program.set("uWaveA", wave.x, wave.y, wave.z, drawnFront(wave, layers));
    program.set("uWaveB", leaving.x, leaving.y, leaving.z, drawnFront(leaving, layers));
    program.set("uSpike", BALL.spikeGap * p.spikeSize * feel.furFine, radius * BALL.spikeHeight * spikiness * (0.8 + 0.2 * mind.interest) * (0.6 + 0.4 * Math.min(feel.fur, 1.5)), waveLength);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
  const frame2 = (now) => {
    const dt = Math.min((now - (last || now)) / 1e3, 0.1);
    last = now;
    step(dt);
    raf = requestAnimationFrame(frame2);
  };
  raf = requestAnimationFrame(frame2);
  return {
    update(next) {
      live = next;
    },
    destroy() {
      cancelAnimationFrame(raf);
      made == null ? void 0 : made.live.asked.delete(onAsked);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerdown", onMove);
      window.removeEventListener("pointerup", onUp);
      document.documentElement.removeEventListener("pointerleave", onLeave);
      window.removeEventListener("blur", onLeave);
    }
  };
}

// engine.js
var widths = fromEntries(FIGURE_NAMES.map((name) => [name, 2 * figureFor(FIGURES[name]).widest * FIT.height]));
function create(options, table) {
  const host2 = newHost();
  enter(host2);
  const visi = createVisi(options);
  const uniforms = new Float32Array(FLOATS);
  const gl = { uniforms, table, clearColor() {
  }, viewport() {
  }, clear() {
  }, drawArrays() {
  } };
  const canvas = { clientWidth: 0, clientHeight: 0, getContext: () => gl, getBoundingClientRect: () => view };
  const view = { left: 0, top: 0, width: 0, height: 0 };
  const spot = { x: 0, y: 0 };
  const element = {
    // of a page; what is looked at
    isConnected: true,
    getBoundingClientRect: () => ({ left: spot.x, top: spot.y, width: 1, height: 1 })
  };
  const mounted = mount(canvas, visi);
  return {
    visi,
    uniforms: uniforms.buffer,
    frame(milliseconds) {
      enter(host2);
      frame(milliseconds);
    },
    resize(width, height, ratio) {
      canvas.clientWidth = view.width = width;
      canvas.clientHeight = view.height = height;
      window.devicePixelRatio = ratio;
    },
    // All in the item's coordinates
    pointer(x, y) {
      enter(host2);
      tell("pointermove", { clientX: x, clientY: y });
    },
    pointerLeft() {
      enter(host2);
      tell("pointerleave");
    },
    lookAt(x, y) {
      spot.x = x;
      spot.y = y;
      mounted.update({ target: { current: element } });
    },
    lookAround: () => mounted.update({})
  };
}
export {
  create,
  widths
};
