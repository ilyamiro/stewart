#version 440
// Made by visi/build.mjs from https://github.com/joshkim456/visi (MIT, see visi/LICENSE), a33c738. Do not edit.

layout(location = 0) in vec4 vertex;
layout(location = 1) in vec2 coordinate;
layout(location = 0) out vec2 at;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    layout(offset = 80) vec2 uRes;
    vec2 uRange;
    vec4 uHead;
    float uDrift;
    vec4 uEye;
    float uPill;
    vec4 uBody;
    vec2 uBallEye;
    float uUnit;
    vec3 uTurn;
    vec2 uOpen;
    float uEyeSize;
    vec4 uEyeForm;
    vec4 uLids;
    float uSag;
    float uFur;
    vec4 uBlob[13];
    vec2 uBlobFat[13];
    vec2 uBlobs;
    float uGlow;
    float uBreath;
    vec2 uGaze;
    float uSway;
    float uZoom;
    vec2 uWide;
    float uTall;
    float uChin;
    vec2 uReach;
    float uClock;
    vec3 uRamp[6];
    vec3 uFlowed;
    vec3 uFlow;
    vec4 uPatch[10];
    vec3 uPatchColor[10];
    float uBall;
    float uSpin;
    float uWobble;
    vec4 uWaveA;
    vec4 uWaveB;
    float uRag;
    vec3 uSpike;
};

void main()
{
    at = coordinate;
    gl_Position = qt_Matrix * vertex;
}
