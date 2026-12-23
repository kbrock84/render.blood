vec3 normal_at(ivec2 p, float v, vec2 grad, float scale){
    int stride=w/4+4;
    int i=(p.y/4+1)*stride+p.x/4+1;
    vec2 uv=(vec2(p%4)+.5)*.25;
    float a=bulk[i], b=bulk[i+1], c=bulk[i+stride], d=bulk[i+stride+1];
    float density=mix(mix(a,b,uv.x),mix(c,d,uv.x),uv.y);
    float gx0=mix(b-bulk[i-1],bulk[i+2]-a,uv.x);
    float gx1=mix(d-bulk[i+stride-1],bulk[i+stride+2]-c,uv.x);
    float gy0=mix(c-bulk[i-stride],d-bulk[i+1-stride],uv.x);
    float gy1=mix(bulk[i+2*stride]-a,bulk[i+2*stride+1]-b,uv.x);
    vec2 g=mix(vec2(gx0,gy0),vec2(gx1,gy1),uv.y)*scale*.125;
    float mass=sat((density-1.)*.32);
    float edge=max(v,0.);
    float radial=sqrt(sat(1.-value[p.y*w+p.x])/(edge+.009))*.86/sqrt(dot(grad,grad)+.000001);
    float local=settings.w*(.56+.44/(1.+2.*edge))/sqrt(edge+.025);
    float detail=mix(radial,local,mass);
    float body=mass*8.4/sqrt(density+2.)*sat(edge*3.5);
    return normalize(vec3(-g*body-grad*detail,1.));
}
float lobe(float x){float v=max(0.,1.-x*x);return v*v*v;}
vec3 light_at(vec3 n, float density, float inset, float gradient){
    vec3 r=2.*n*n.z-vec3(0,0,1);
    float face=sat(r.z*4.+.6);
    float edge=1.-n.z;
    float fresnel=edge*edge*edge*edge*edge;
    float panel=r.y+.69-r.x*.22;
    float window=lobe((r.x+.26)*1.64)*face;
    float focus=1.-.68*sat((gradient-.058)*6.9);
    float key=(1.15*lobe(panel*16.*focus)+.17*lobe(panel*4.2)+.29*lobe((panel-.099)*28.*focus))*window;
    float point=lobe((r.x+.53)*8.4*focus)*lobe((r.y+.48)*10.*focus)*face;
    float strip=lobe((r.x-.86+r.y*.17)*13.*focus)*lobe((r.y+.22)*1.49)*face;
    float bounce=lobe((r.y-.72+.22*r.x)*6.)*sat(-r.z*3.5)*sat(.6+r.x);
    float fill=lobe((r.y+.41)*1.9)*lobe((r.x+.18)*1.45)*face;
    float soft=.21*lobe((r.x+.88)*7.)*lobe(r.y*1.42);
    float sky=.066*fill+.15*lobe((n.y+.86)*4.8);
    float horizon=lobe((r.y+.18+.22*r.x)*5.)*lobe((r.x-.55)*2.75)*face;
    float bevel=lobe((n.z-.39)*8.6)*sat(-.77*n.y-.63*n.x);
    float reflectance=settings.z*(1.+4.*fresnel)*(.56+.44*focus);
    float white=reflectance*(key+1.28*point+.30*bounce+soft);
    float cool=reflectance*(.84*strip+sky+.42*bevel+.057*horizon);
    float film=1./(1.+max(density,0.)*2.9);
    float back=sat(.36+n.y*.65+n.x*.51);
    float contour=sat(inset*.35);
    float red=(.068+film*.42+.23*lobe((n.z-.72)*3.35))*(.48+back)*(.11+.89*contour);
    float rim=(.43*lobe((n.z-.31)*9.)+.32*lobe((n.z-.63)*6.4))*back*back*contour;
    return dark.rgb+light.rgb*red+rimColor.rgb*rim+vec3(273,255,248)*white+vec3(180,218,255)*cool;
}
void main(){
    ivec2 p=ivec2(gl_GlobalInvocationID.xy);
    if(p.x>=w||p.y>=h)return;
    int i=p.y*w+p.x;
    float v=value[i]-settings.y;
    vec3 color=background.rgb;
    if(p.x>0&&p.y>0&&p.x<w-1&&p.y<h-1&&v>=-.19){
        vec2 delta=vec2(value[i+1]-value[i-1],value[i+w]-value[i-w])*.5;
        float grad=sqrt(dot(delta,delta)+.000001);
        float inset=v/grad;
        float scale=settings.x;
        float alpha=sat(.5+inset);
        if(alpha>0.)color=mix(color,light_at(normal_at(p,v,delta*scale,scale),v,inset/scale,grad),alpha);
    }
    pixel[i]=packUnorm4x8(vec4(color/255.,1.));
}
