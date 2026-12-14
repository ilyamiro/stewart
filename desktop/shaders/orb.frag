#version 440

// The Start button: a dark disc with the power symbol. Pressing it lets light in where it is touched, and the symbol
// closes to a ring while Stewart starts. One unit is the radius of the disc; the item is three times as wide.

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float time;
    float pixel;   // the size of a pixel
    float hover;   // all from 0 to 1
    float flood;   // how much of it is full of light
    float power;   // it is starting
    float melt;    // it dissolves in the light around it
    vec2 touch;    // where it was pressed
    vec4 base;
    vec4 accent;
};

const float TAU = 6.2831853;

float line(float distance, float width)
{
    return 1.0 - smoothstep(width - pixel, width + pixel, abs(distance));
}

void main()
{
    vec2 p = (qt_TexCoord0 * 2.0 - 1.0) * vec2(3.0, -3.0);
    float r = length(p);
    float turn = atan(p.x, p.y) / TAU; // 0 at the top, clockwise

    float height = 0.5 + 0.5 * p.y;
    vec3 disc = mix(base.rgb, accent.rgb, 0.10 + 0.07 * height + 0.10 * hover);
    disc += accent.rgb * smoothstep(0.90, 1.0, r) * (0.10 + 0.12 * height); // the light on its edge
    float lit = 1.0 - smoothstep(2.6 * flood - 0.7, 2.6 * flood + 0.05, length(p - touch));
    disc = mix(disc, accent.rgb * (0.86 + 0.14 * height), lit);

    float gap = mix(0.115, -0.02, smoothstep(0.0, 0.7, power));
    float symbol = line(r - 0.33, 0.034) * smoothstep(gap - 0.02, gap + 0.02, abs(turn));
    symbol *= mix(1.0, 0.25 + 0.75 * pow(1.0 - fract(time * 0.55 - turn), 1.6), smoothstep(0.5, 1.0, power));
    float stroke = length(p - vec2(0.0, clamp(p.y, 0.14, mix(0.42, 0.14, power))));
    symbol = max(symbol, line(stroke, 0.034) * (1.0 - smoothstep(0.4, 0.9, power)));
    vec3 ink = mix(mix(accent.rgb, vec3(1.0), 0.25 + 0.35 * hover), base.rgb, lit);
    disc = mix(disc, ink, symbol * (1.0 - smoothstep(0.0, 0.35, melt)));

    // Its edge becomes softer and softer, until it is only light
    float soft = pixel + 1.3 * melt;
    float solid = 1.0 - smoothstep(1.0 - soft, 1.0 + soft, r);
    solid *= 1.0 - smoothstep(0.1, 1.0, melt);
    fragColor = vec4(disc, 1.0) * solid * qt_Opacity;
}
