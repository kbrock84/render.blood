// shape = pixel x, y, radius, bounding radius. axis = direction, across, along.
shared uint candidates[256];
shared uint used;
void main(){
    ivec2 p=ivec2(gl_GlobalInvocationID.xy);
    uint k=gl_LocalInvocationIndex;
    int stride=w/4+4;
    if(k==0u) used=0u;
    barrier();
    if(k<uint(n)){
        vec4 a=drops[k].shape;
        vec2 dist=abs(a.xy-(vec2(gl_WorkGroupID.xy)*16.+8.));
        if(max(dist.x,dist.y)<=a.w+8.) candidates[atomicAdd(used,1u)]=k;
    }
    barrier();
    if(p.x<w && p.y<h){
        float v=0.;
        vec2 xy=vec2(p)+0.5;
        for(uint j=0u;j<used;j++){
            Particle d=drops[candidates[j]];
            vec2 r=xy-d.shape.xy;
            float s=dot(r,d.axis.xy);
            float q=max(0.,1.-(dot(r,r)*d.axis.z+s*s*d.axis.w)/(d.shape.z*d.shape.z));
            v+=d.weight.x*q*q*q;
        }
        value[p.y*w+p.x]=v;
    }
    if(p.x<stride && p.y<h/4+4){
        float v=0.;
        for(int j=0;j<n;j++){
            vec4 a=drops[j].shape;
            vec2 r=vec2(p)-1.-a.xy*0.25;
            float radius=a.z*.92;
            float q=max(0.,1.-dot(r,r)/(radius*radius));
            v+=drops[j].weight.x*q*q*q;
        }
        bulk[p.y*stride+p.x]=v;
    }
}
