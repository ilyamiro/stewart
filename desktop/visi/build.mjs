// Makes the app's visi from https://github.com/joshkim456/visi: qml/visi.mjs, its engine for Qt's JavaScript, and
// shaders/visi.vert and shaders/visi.frag. Only needed to take over a newer visi or another figure:
//
//   git clone https://github.com/joshkim456/visi /tmp/visi && git -C /tmp/visi checkout a33c73865b6911dc2fb98b63017af10dca7442cb
//   nix-shell -p nodejs esbuild --run "node desktop/visi/build.mjs /tmp/visi"
//
// qt.patch replaces WebGL and spares the engine the work for what is at rest. Everything that is the same in every frame
// of the one figure the app shows becomes a constant in the shader, so that the graphics driver can leave out the rest.
import { execFileSync } from "node:child_process"
import { cpSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"

export const FIGURE = { figure: "visitor" }
const CONSTANT = ["uRange", "uHead", "uDrift", "uEye", "uPill", "uBody", "uBallEye", "uShow", "uLift", "uFace", "uSoft",
                  "uSlide", "uBallR"]
const SIZES = { float: 1, vec2: 2, vec3: 3, vec4: 4 }
const COMMIT = "a33c73865b6911dc2fb98b63017af10dca7442cb"

const here = dirname(fileURLToPath(import.meta.url))
const desktop = dirname(here)
const work = mkdtempSync(join(tmpdir(), "visi-"))
process.on("exit", () => rmSync(work, { recursive: true, force: true }))

cpSync(join(process.argv[2], "src"), join(work, "src"), { recursive: true })
execFileSync("patch", ["-p1", "--quiet", "-i", join(here, "qt.patch")], { cwd: work, stdio: "inherit" })
for (const file of ["host.js", "engine.js"])
    cpSync(join(here, file), join(work, file))
for (const file of readdirSync(join(work, "src/core"), { recursive: true }).filter(file => file.endsWith(".ts"))) {
    const path = join(work, "src/core", file)
    writeFileSync(path, readFileSync(path, "utf8")
        .replace(/\b(\w+)\.flatMap\(/g, "flatMap($1, ")
        .replace(/\b(\w+)\.flat\(\)/g, "flat($1)")
        .replace(/\bObject\.fromEntries\(/g, "fromEntries("))
}

// The uniforms and where each is in a std140 block, counted in floats, after Qt's matrix and opacity.
const { FRAGMENT } = await load("src/core/shader/shader.ts")
const uniforms = [...FRAGMENT.matchAll(/^uniform (float|vec[234]) (\w+)(?:\[(\w+)\])?;/gm)].map(([, type, name, count]) =>
    ({ type, name, count: count && Number(count === "BLOBS" ? FRAGMENT.match(/BLOBS = (\d+)/)[1] : count) }))
const START = 20

function layOut(members) {
    const layout = {}
    let at = 0
    for (const { type, name, count } of members) {
        const size = SIZES[type]
        const align = count || size === 3 ? 4 : size
        at = Math.ceil((START + at) / align) * align - START
        layout[name] = at
        at += count ? 4 * count : size
    }
    writeFileSync(join(work, "src/core/layout.ts"),
                  `export const LAYOUT: Record<string, number> = ${JSON.stringify(layout)};\nexport const FLOATS = ${Math.ceil((START + at) / 4) * 4 - START};\n`)
    return layout
}

function bundle(entry, out) {
    execFileSync("esbuild", [entry, "--bundle", "--format=esm", "--target=es2016", "--inject:./host.js", "--legal-comments=none",
                             "--log-level=warning", `--outfile=${out}`], { cwd: work, stdio: "inherit" })
}

async function load(entry) {
    const out = join(work, `${Math.random()}.mjs`)
    bundle(entry, out)
    return import(pathToFileURL(out))
}

// The constants, from the engine itself, with everything it does tried out
const layout = layOut(uniforms)
const { create } = await load("engine.js")
const engine = create(FIGURE, () => {})
const values = new Float32Array(engine.uniforms)
engine.resize(170, 170, 1)
const constants = {}
let now = 0
for (const activity of ["idle", "listen", "think", "speak", "work"]) {
    engine.visi[activity]()
    engine.visi.form(activity === "work" ? "ball" : "figure")
    for (const feeling of ["neutral", "calm", "warm", "curious", "unsure", "delighted", "startled", "angry", "deflated", "docile", "disdainful"]) {
        engine.visi.feel(feeling)
        for (let i = 0; i < 60; i++) {
            engine.pointer(300 * Math.sin(now / 700), 200 * Math.cos(now / 900))
            engine.frame(now += 16)
            for (const name of CONSTANT) {
                const { type } = uniforms.find(uniform => uniform.name === name)
                const value = [...values.subarray(layout[name], layout[name] + SIZES[type])].join()
                if ((constants[name] ??= value) !== value)
                    throw new Error(`${name} is not constant: ${constants[name]}, then ${value}`)
            }
        }
    }
}

const varying = uniforms.filter(uniform => !CONSTANT.includes(uniform.name))
layOut(varying)
const head = `// Made by visi/build.mjs from https://github.com/joshkim456/visi (MIT, see visi/LICENSE), ${COMMIT.slice(0, 7)}. Do not edit.\n`
bundle("engine.js", join(work, "visi.mjs"))
writeFileSync(join(desktop, "qml/visi.mjs"), head + readFileSync(join(work, "visi.mjs"), "utf8"))

const block = `layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
${varying.map(({ type, name, count }, i) => `    ${i === 0 ? "layout(offset = 80) " : ""}${type} ${name}${count ? `[${count}]` : ""};`).join("\n")}
};
`
const number = value => Number.isInteger(Number(value)) ? `${Number(value)}.0` : value
const fixed = CONSTANT.map(name => {
    const { type } = uniforms.find(uniform => uniform.name === name)
    return `const ${type} ${name} = ${type}(${constants[name].split(",").map(number).join(", ")});`
}).join("\n")

let fragment = FRAGMENT
    .replace(/^precision .*\n/m, "")
    .replace(/^uniform sampler2D (\w+);.*\n/m, "")
    .replace(/^uniform .*\n/gm, "")
    .replace(/texture2D\(/g, "texture(")
    .replace(/gl_FragColor = (.*);/, "fragColor = $1 * qt_Opacity;")
    .replace(/gl_FragCoord\.xy/g, "(vec2(at.x, 1.0 - at.y) * uRes)")
writeFileSync(join(desktop, "shaders/visi.frag"), `#version 440
${head}
layout(location = 0) in vec2 at;
layout(location = 0) out vec4 fragColor;
layout(binding = 1) uniform sampler2D uOutline;
${block}
${fixed}
${fragment.trim()}
`)
writeFileSync(join(desktop, "shaders/visi.vert"), `#version 440
${head}
layout(location = 0) in vec4 vertex;
layout(location = 1) in vec2 coordinate;
layout(location = 0) out vec2 at;
${block}
void main()
{
    at = coordinate;
    gl_Position = qt_Matrix * vertex;
}
`)
