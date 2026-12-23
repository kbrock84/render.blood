#version 430
// One dispatch per clipped panel, packed into one RGBA readback.
// Match Canvas.glass in src/glass.blood. Alpha preserves the layer below.
layout(local_size_x=16,local_size_y=16) in;
layout(std430,binding=3) writeonly buffer OutputData { uint pixel[]; };
layout(location=0) uniform int offset;
layout(location=1) uniform vec4 tile;
layout(location=2) uniform vec4 rect;
layout(location=3) uniform vec4 tintFocus;
layout(location=4) uniform vec4 lamp;
layout(location=5) uniform vec4 style;
float sat(float x) { return clamp(x,0.,1.); }
float sky(float v) {
    if(v<.08) return .132-v*.98;
    if(v<.48) return .0536-(v-.08)*.115;
    if(v<.94) return .0076+(v-.48)*.045;
    return .0283+(v-.94)*1.25;
}
float reflection(vec2 uv) {
    float t=(uv.x+.2*uv.y)/1.04;
    if(t<.12) return sat(t/.12)*.072;
    if(t<.21) return (.21-t)*.8;
    return sat((t-.8)/.17)*.072;
}
void main() {
    ivec2 xy=ivec2(gl_GlobalInvocationID.xy);
    if(xy.x>=int(tile.z)||xy.y>=int(tile.w)) return;
    int i=offset+xy.y*int(tile.z)+xy.x;
    float scale=style.x, focus=tintFocus.w, bloom=lamp.z;
    vec3 tint=tintFocus.rgb;
    vec2 p=(vec2(xy)+tile.xy+.5)/scale;
    vec2 uv=clamp((p-rect.xy)/rect.zw,0.,1.);
    vec2 q=abs(p-(rect.xy+rect.zw*.5))-rect.zw*.5;
    float d=min(q.x,q.y)>0. ? length(q) : max(q.x,q.y);
    float dist=d/lamp.w;
    float roll=1./(1.+dist*dist*.5);
    float glow=roll*roll*roll*(.104+.25*focus+.19*bloom);
    float edge=sat((style.z-abs(d))*scale+.5);
    if(d>0. && edge==0.) {
        pixel[i]=packUnorm4x8(vec4(tint/255.,glow));
        return;
    }
    vec3 body=mix(vec3(5,6,11),tint,.061+.077*bloom+.052*focus);
    vec3 base=mix(body,vec3(208,222,255),sky(uv.y));
    vec3 color=mix(mix(base,vec3(200,219,255),reflection(uv)),tint,glow*.66);
    vec2 l=(p-lamp.xy)/style.y;
    vec2 rotated=vec2(.94*l.x+.342*l.y,.94*l.y-.342*l.x);
    float power=sat(1.-length(rotated/vec2(103,158)));
    float shine=power*power*bloom;
    color=mix(color,vec3(157,66,255),shine*.16);
    color=mix(color,vec3(239,212,255),shine*shine*.066);
    float alpha=1.;
    if(edge>0.) {
        float t=(uv.x+.22*uv.y)/1.0484;
        float white=max(sat(1.-t/.28),sat(1.-abs(t-.93)/.18));
        float shadow=sat(1.-abs(t-.43)/.29);
        vec3 border=mix(tint,vec3(3,5,27),.46*shadow+.068);
        border=mix(border,vec3(241,247,255),white*white*.74);
        border=mix(border,vec3(255,234,255),shine*.55+focus*.13);
        if(d>0.) {
            color=border;
            alpha=edge+(1.-edge)*glow;
        } else color=mix(color,border,edge);
    }
    pixel[i]=packUnorm4x8(vec4(color/255.,alpha));
}
