#version 440

// The light of the Start button on the whole chat. Lengths are in pixels.

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float strength;
    float reach;   // how far it spreads
    float swell;   // from 0 to 1 while a wave of light runs through it
    vec2 size;     // of the chat
    vec2 source;   // where the button is
    vec4 accent;
    vec4 warm;
    vec4 cool;
};

float bell(float x)
{
    return exp(-x * x);
}

void main()
{
    vec2 p = (qt_TexCoord0 * size - source) / reach;
    float far = length(p * vec2(0.8, 1.0)); // wider than high, as the chat

    // Bright at the button and still there at the edges, without an end that can be seen
    float light = 0.5 * exp(-3.2 * far) + 0.5 / (1.0 + 5.0 * far * far);
    vec3 color = accent.rgb * light;
    color += 0.35 * warm.rgb * bell(length(p - vec2(-0.75, 0.35)) * 1.1) * light;
    color += 0.45 * cool.rgb * bell(length(p - vec2(0.75, -0.25)) * 1.1) * light;
    color += 0.2 * accent.rgb * bell((far - 1.6 * swell) * 2.6) * sin(3.14159 * swell) * (1.0 - swell);

    // So dark a gradient would show steps
    float grain = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - 0.5;
    fragColor = vec4(max(vec3(0.0), color * strength + grain / 255.0), 0.0) * qt_Opacity; // added to what is below
}
