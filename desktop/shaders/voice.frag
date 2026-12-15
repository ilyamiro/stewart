#version 440

// The user's voice, as bars or as a wave: small and centred, or across the whole chat, rising from the lower edge with a glow.

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float time;
    float speaking; // 0 to 1
    float wave;     // 1: a wave, 0: bars
    float across;   // 1: the wide one
    float ground;   // across: how far it rises before the voice is added, in pixels
    float loud0;    // the loudness by band, the lowest tones first, 0 to 1
    float loud1;
    float loud2;
    float loud3;
    float loud4;
    vec2 size;      // in pixels
    vec4 accent;
    vec4 warm;
    vec4 cool;
    vec4 quiet;
};

// Not an array: OpenGL ES, as Qt uses it, cannot fill one.
float loud(int band)
{
    return band == 0 ? loud0 : band == 1 ? loud1 : band == 2 ? loud2 : band == 3 ? loud3 : loud4;
}

float bell(float x)
{
    return exp(-x * x);
}

// The loudness at `at` from 0, the lowest tones, to 1.
float tone(float at)
{
    float band = clamp(at, 0.0, 1.0) * 4.0;
    int low = int(band);
    return mix(loud(low), loud(low + 1), smoothstep(0.0, 1.0, fract(band)));
}

// How high the wide one is at x from -1 to 1: a hill for each band, wandering about.
float hills(float x)
{
    float sum = 0.0;
    for (int i = 0; i < 5; i++) {
        float centre = 0.8 * sin(time * (0.5 + 0.13 * float(i)) + float(i) * 2.4);
        float width = 0.34 - 0.035 * float(i);
        sum += loud(i) * bell((x - centre) / width);
    }
    sum *= 1.0 + 0.10 * sin(x * 11.0 + time * 4.0) + 0.07 * sin(x * 19.0 - time * 5.5);
    return sum / (1.0 + 0.45 * sum);
}

vec3 tint(float x)
{
    vec3 side = mix(cool.rgb, warm.rgb, smoothstep(-0.8, 0.8, x + 0.35 * sin(time * 0.6)));
    return mix(accent.rgb, side, 0.25 + 0.55 * abs(x));
}

vec4 acrossTheChat(vec2 at, float x)
{
    float up = size.y - at.y;
    float room = size.y - ground;
    float hill = hills(x);
    float height = ground * 0.8 + room * 0.85 * hill;
    float above = max(0.0, up - height);
    float shape;
    float edge = 0.0;
    if (wave > 0.5) {
        shape = smoothstep(0.0, 1.5, height - up) * mix(0.08, 0.36, clamp(up / height, 0.0, 1.0));
        edge = bell((up - height) / 2.2);
        float second = ground * 0.7 + room * 0.7 * hills(-x * 0.9); // a fainter one behind it
        shape += smoothstep(0.0, 1.5, second - up) * 0.12 + bell((up - second) / 1.6) * 0.25;
    } else {
        float pitch = 14.0;
        float start = fract(size.x / pitch * 0.5) * pitch; // the bars are centred
        float centre = (floor((at.x - start) / pitch) + 0.5) * pitch + start;
        float middle = centre / size.x * 2.0 - 1.0;
        float jitter = 0.72 + 0.28 * sin(centre * 1.7 + time * 6.0);
        height = ground * 0.8 + room * 0.95 * hills(middle) * jitter;
        vec2 d = vec2(at.x - centre, max(0.0, up - height + 4.0));
        shape = (1.0 - smoothstep(3.5, 4.5, length(d))) * mix(0.12, 0.8, clamp(up / height, 0.0, 1.0));
    }
    float glow = exp(-above / (room * 0.28)) * (0.09 + 0.17 * hill) + exp(-up / (size.y * 0.3)) * 0.16;
    glow *= smoothstep(0.0, 0.25, 1.0 - up / size.y);
    vec3 color = tint(x) * (shape + glow) + mix(tint(x), vec3(1.0), 0.45) * edge * 0.9;
    float alpha = clamp(shape + glow * 0.6 + edge * 0.9, 0.0, 1.0);
    return vec4(color, alpha) * speaking;
}

vec4 small(vec2 at, float x)
{
    float y = at.y - size.y * 0.5;
    if (wave < 0.5) {
        const float PITCH = 7.0, RADIUS = 2.0;
        float centre = (floor(at.x / PITCH) + 0.5) * PITCH;
        float middle = abs(centre / size.x * 2.0 - 1.0);
        float reach = (size.y * 0.5 - RADIUS) * tone(middle) * (0.84 + 0.16 * sin(centre * 1.7 + time * 7.0));
        float d = length(vec2(at.x - centre, max(0.0, abs(y) - reach)));
        float shape = 1.0 - smoothstep(RADIUS - 0.5, RADIUS + 0.5, d);
        return vec4(mix(quiet.rgb, tint(x * 0.6), speaking), 1.0) * shape;
    }
    float ends = pow(max(0.0, 1.0 - x * x), 2.0);
    vec4 sum = vec4(0.0);
    for (int i = 0; i < 3; i++) {
        float part = float(i);
        float swing = ends * mix(tone(part * 0.35), loud(0), 0.35) * (size.y * 0.5 - 2.0)
            * sin(x * (4.2 + 1.9 * part) + time * (5.0 + 1.7 * part) * (i == 1 ? -1.0 : 1.0) + part * 2.1);
        float inside = smoothstep(-0.7, 0.7, y * sign(swing)) * smoothstep(-0.7, 0.7, abs(swing) - abs(y))
            * mix(0.15, 0.6, clamp(abs(y / (abs(swing) + 0.01)), 0.0, 1.0));
        float edge = (1.0 - smoothstep(0.4, 1.5, abs(y - swing))) * smoothstep(0.0, 0.6, ends);
        vec3 color = i == 0 ? accent.rgb : i == 1 ? warm.rgb : cool.rgb;
        float alpha = (inside + edge * 0.85) * speaking;
        sum += vec4(color, 1.0) * alpha * (1.0 - sum.a * 0.5);
    }
    float rest = (1.0 - smoothstep(0.5, 1.5, abs(y))) * smoothstep(0.0, 0.15, 1.0 - abs(x)) * (1.0 - speaking);
    return min(sum + vec4(quiet.rgb, 1.0) * rest, vec4(1.0));
}

void main()
{
    vec2 at = qt_TexCoord0 * size;
    float x = qt_TexCoord0.x * 2.0 - 1.0;
    fragColor = (across > 0.5 ? acrossTheChat(at, x) : small(at, x)) * qt_Opacity;
}
