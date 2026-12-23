#version 430
layout(local_size_x=16,local_size_y=16) in;
struct Particle {vec4 shape;vec4 axis;vec4 weight;};
layout(std430,binding=0) readonly buffer InputData { Particle drops[]; };
layout(std430,binding=1) buffer Field {float value[];};
layout(std430,binding=2) buffer Coarse {float bulk[];};
layout(std430,binding=3) writeonly buffer OutputData {uint pixel[];};
layout(location=0) uniform int w;
layout(location=1) uniform int h;
layout(location=2) uniform int n;
float sat(float a){return clamp(a,0.,1.);}
layout(location=3) uniform vec4 settings; // scale, threshold, gloss, relief
layout(location=4) uniform vec4 background;
layout(location=5) uniform vec4 dark;
layout(location=6) uniform vec4 light;
layout(location=7) uniform vec4 rimColor;
