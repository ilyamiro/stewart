#version 440

// The Start button: a glass ball with light moving in it and the power symbol, which closes to a ring once it starts.
// One unit is the radius of the ball; the item is three times as wide as the ball, for the glow around it.

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float time;
    float pixel;   // the size of a pixel
    float hover;   // all from 0 to 1
    float power;   // it is starting
    float burst;   // it has started
    vec2 pointer;
    vec4 accent;
    vec4 warm;
    vec4 cool;
};

const float TAU = 6.2831853;

float hash(vec2 p)
{
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

float noise(vec2 p)
{
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}

float clouds(vec2 p)
{
    float sum = 0.0, part = 0.5;
    for (int i = 0; i < 4; i++) {
        sum += part * noise(p);
        p = mat2(1.6, 1.2, -1.2, 1.6) * p;
        part *= 0.5;
    }
    return sum;
}

float bell(float x)
{
    return exp(-x * x);
}

float line(float distance, float width)
{
    return 1.0 - smoothstep(width - pixel, width + pixel, abs(distance));
}

// A light running around with a tail behind it, at `angle` from 0 to 1.
float comet(float angle, float at, float tail)
{
    return pow(1.0 - fract(at - angle), tail);
}

void main()
{
    vec2 p = (qt_TexCoord0 * 2.0 - 1.0) * vec2(3.0, -3.0);
    float around = atan(p.x, p.y); // 0 at the top, clockwise
    float turn = around / TAU;
    float life = 0.25 + 0.4 * hover + 0.75 * power;

    float swell = (0.008 + 0.018 * hover + 0.028 * power)
        * (sin(3.0 * around + time * 1.3) + 0.6 * sin(5.0 * around - time * 1.9));
    float r = length(p) / (1.0 + swell);

    // The ball
    float depth = sqrt(max(0.0, 1.0 - r * r));
    vec2 inside = p * (1.5 - 0.6 * depth) - pointer * 0.25 * hover;
    vec2 drift = vec2(clouds(inside * 1.3 + time * 0.22), clouds(inside * 1.3 - time * 0.19 + 7.3));
    float light = clouds(inside * 1.5 + 2.4 * drift + time * 0.1);
    vec3 fluid = mix(accent.rgb * 0.22, accent.rgb, smoothstep(0.3, 0.75, light));
    fluid = mix(fluid, warm.rgb, smoothstep(0.45, 0.85, drift.x) * 0.75);
    fluid = mix(fluid, cool.rgb, smoothstep(0.5, 0.9, drift.y) * 0.75);
    vec3 ball = mix(vec3(0.075, 0.065, 0.11), fluid, min(1.0, 0.3 + 0.7 * life) * mix(smoothstep(0.1, 0.7, light), 1.0, 0.35 * power));
    ball *= 0.5 + 0.5 * depth + 0.5 * power * (1.0 - depth); // darker towards the edge
    ball += accent.rgb * pow(1.0 - depth, 3.0) * (0.45 + 0.8 * life);
    ball += vec3(1.0) * exp(-dot(p - pointer, p - pointer) * 5.0) * 0.16 * hover;
    ball += vec3(1.0) * smoothstep(0.55, 0.0, length((p - vec2(-0.32, 0.62)) * vec2(1.0, 1.9))) * 0.13; // reflection
    ball += vec3(1.0) * (1.0 - burst) * step(0.0001, burst) * 0.8;

    // The power symbol
    float gap = mix(0.115, -0.02, smoothstep(0.0, 0.6, power));
    float symbol = line(length(p) - 0.33, 0.032) * smoothstep(gap - 0.02, gap + 0.02, abs(turn));
    symbol *= mix(1.0, 0.3 + 0.7 * comet(turn, time * 0.35, 2.0), smoothstep(0.4, 1.0, power));
    float stroke = length(p - vec2(0.0, clamp(p.y, 0.14, mix(0.4, 0.14, power))));
    symbol = max(symbol, line(stroke, 0.032) * (1.0 - smoothstep(0.5, 1.0, power)));
    ball = mix(ball, vec3(1.0), symbol * (0.72 + 0.28 * max(hover, power)));

    float solid = 1.0 - smoothstep(1.0 - pixel, 1.0 + pixel, r);
    vec4 color = vec4(ball * solid, solid);

    // Around it: the glow, and lights on two orbits
    float off = max(0.0, r - 1.0);
    float edge = 1.0 - smoothstep(2.2, 3.0, length(p));
    vec3 tint = mix(accent.rgb, mix(warm.rgb, cool.rgb, 0.5 + 0.5 * sin(around + time * 0.7)), 0.45);
    vec3 aura = tint * exp(-off * 3.4) * life * 0.55;
    float orbits = line(r - 1.26, 0.007) * (0.16 + (0.35 + 0.65 * hover) * comet(turn, time * 0.16, 5.0));
    orbits += line(r - 1.26, 0.014) * power * comet(turn, time * 0.3, 4.0);
    orbits += line(r - 1.45, 0.010) * max(0.35 * hover, power) * comet(-turn, time * 0.21, 6.0);
    aura += mix(tint, vec3(1.0), 0.35) * orbits;

    // Waves running outwards while it starts, and a big one when it has
    float wave = fract(time * 0.28);
    aura += tint * bell((r - 1.0 - 1.5 * wave) * 9.0) * pow(1.0 - wave, 2.0) * power * 0.35;
    aura += mix(tint, vec3(1.0), 0.4) * bell((r - 1.0 - 1.9 * burst) * mix(14.0, 4.0, burst))
        * (1.0 - burst) * step(0.0001, burst);

    color.rgb += aura * edge * (1.0 - solid);
    color.a = max(color.a, max(aura.r, max(aura.g, aura.b)) * 0.5 * edge * (1.0 - solid));
    fragColor = color * qt_Opacity;
}
