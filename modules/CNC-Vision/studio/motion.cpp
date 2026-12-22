#include <vector>
#include <cmath>
#include <algorithm>
#include <cstring>
#include <cstdint>
using namespace std;
const float PI=3.14159265;
float sat(float u){return clamp(u,0.f,1.f);}
float smooth(float u){u=sat(u);return u*u*(3-2*u);}
struct V{
 float x=0,y=0,z=0;
 V operator+(V p)const{return{x+p.x,y+p.y,z+p.z};}
 V operator-(V p)const{return{x-p.x,y-p.y,z-p.z};}
 V operator*(float f)const{return{x*f,y*f,z*f};}
 float dot(V b)const{return x*b.x+y*b.y+z*b.z;}
 V cross(V b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
 V unit()const{return (*this)*(1.f/sqrtf(dot(*this)+1e-10f));}
};
V mix(V a,V b,float t){return a*(1-t)+b*t;}
V rgb(int c){return V{float(c>>16&255),float(c>>8&255),float(c&255)};}
const V X{1,0,0},Y{0,1,0},Z{0,0,1};
struct Vertex{V p,n,c;float grain;};
struct Face{Vertex a,b,c;};
vector<Face> faces;
struct Ring{float x,y,z,w,h,tilt=0;};
struct Hand{
 V orig,u,v,w;
 float grab;
 V skin=rgb(0xd2906b),nail=rgb(0xe8ac93);
 Hand(V pos,float theta,float pitch,float roll,float g):orig(pos),grab(g){
  u={cosf(theta)*cosf(pitch),sinf(theta)*cosf(pitch),sinf(pitch)};
  V a=Z.cross(u).unit();v=a*cosf(roll)+u.cross(a)*sinf(roll);w=u.cross(v);
 }
 V world(V p){return orig+u*p.x+v*p.y+w*p.z;}
 void join(Vertex a,Vertex b,Vertex c,Vertex d){faces.push_back({a,b,c});faces.push_back({c,d,a});}
 void tube(vector<Ring> rings,V color,int typ=0,float phase=0){
  const int N=32;
  int L=rings.size();
  vector<Vertex> vs(N*L);
  auto get=[&](int i,int j)->Vertex&{return vs[N*clamp(i,0,L-1)+(j+N)%N];};
  for(int i=0;i<L;i++)for(int j=0;j<N;j++){
   Ring r=rings[i];
   float a=j*2*PI/N,k=cosf(a),l=sinf(a),b=r.tilt,amp=1,br=1;
   if(typ==2){
    amp=1+.045f*sinf(a*6+.4f*r.x)+.032f*sinf(a*9-.28f*r.x)+.029f*cosf(4*a-r.x*.6f)+.056f*sinf(r.x*1.48f+2*sinf(a*2)+.8f*cosf(a*3));
    br=.96+.05*sinf(6*a-r.x*.54f);
   }
   if(typ==3){amp=1+.014f*cosf(16*a);br=.87+.12*cosf(16*a);}
   V p={r.x-k*r.w*amp*sinf(b),r.y+k*r.w*amp*cosf(b),r.z+l*amp*r.h};
   if(typ==1){p.z+=.13f*cosf(3.2f*p.y)*sat(l)*smooth((p.x-2)/5);br=1-.08f*sat(-l);}
   if(typ==4){br=1-.095f*powf(fabsf(sinf(phase+1.7f*r.x)),8.f);}
   get(i,j)={world(p),{},color*br,typ==2||typ==3?9.f:2.6f};
  }
  for(int i=0;i<L;i++)for(int j=0;j<N;j++){
   auto&pt=get(i,j);
   pt.n=(get(i,j+1).p-get(i,j-1).p).cross(get(i+1,j).p-get(i-1,j).p).unit();
  }
  for(int i=1;i<L;i++)for(int j=0;j<N;j++)join(get(i-1,j),get(i-1,j+1),get(i,j+1),get(i,j));
 }
 void box(V c,V size,V color,float wood=0){
  V dim[3]={X*(size.x/2),Y*(size.y/2),Z*(size.z/2)},axes[3]={u,v,w};
  for(int j=0;j<3;j++)for(int sign:{1,-1}){
   auto p=c+dim[j]*sign;
   V a=dim[(j+1)%3],b=dim[(j+2)%3];
   auto pt=[&](V f){return Vertex{world(f),axes[j]*sign,color,wood? -1.f:2.f};};
   join(pt(p-a-b),pt(p-a+b),pt(p+a+b),pt(p+a-b));
  }
 }
 void build(int clothing,bool bare=false){
  tube({{-47,0,3,0.12,0.12},{-36,0,2,3.1,3.1},{-29,0,1.2,4.34,4.3},{-22,0,.7,4.6,4.4},{-16,0,.42,4.35,3.92},{-9,0,.16,3.55,2.97},{-4,0,0,3.02,2.43},{-.2,0,0,2.96,2.02},{1,0,0,3.11,2.06},{2,.08,.04,3.57,2.12},{4,.18,.08,4.12,2.21},{6,.13,.16,4.28,1.98},{7.6,.05,.02,4.17,1.68},{8.8,.07,-.11,4,1.16},{9.6,.19,-.18,3.55,.62},{9.85,.19,-.3,.12,.1}},skin,1);
  for(int j=0;j<4;j++){
   float ln[]={9.06f,9.62f,8.85f,7.35f};
   float base=7.87f-j*.1f,a=3.16f-j*2.08f,wid=1.065f-.047f*j,ang=(1.65f-j)*(.092f-.04f*grab);
   float curl=.32f+grab*.6f+.12f*j;
   vector<Ring> finger;
   auto at=[&](float f,float w1,float h,float lift=0.f){
    float bend=curl*(.55f+.7f*f);
    float x=ln[j]*f*cosf(bend*.66f)+base;
    float y=a+ang*f*ln[j],z=.21f-.08f*j-.1f*grab-f*f*curl*3.9f;
    return Ring{x,y,z+lift,wid*w1,wid*h,ang};
   };
   for(auto r:vector<V>{{-.12,.42,.51},{0,1.01,1.13},{.13,1,1.14},{.25,.93,.94},{.40,.91,.86},{.49,.97,.99},{.535,.91,.88},{.63,.82,.82},{.73,.85,.81},{.79,.81,.739},{.87,.83,.72},{.94,.75,.65},{.98,.53,.43},{1,.13,.1},{1.005,.001,.001}})finger.push_back(at(r.x,r.y,r.z));
   tube(finger,skin,4,j*.7);
   vector<Ring> nails;
   for(auto f:vector<V>{{.794,.1,.68},{.81,.48,.70},{.85,.585,.71},{.92,.56,.67},{.963,.39,.53},{.97,.07,.475}})
    nails.push_back(at(f.x,f.y,.115,f.z*wid));
   tube(nails,nail);
  }
  tube({{1.1,1.3,-.48,.02,.01,.42},{2.4,2,-.36,1.48,1.56,.61},{3.8,3.11,-.5,1.79,1.64,.8},{4.88,4.25,-.76,1.65,1.55,.78},{5.99,5.42,-1.17,1.38,1.37,.75},{7,6.1,-1.51,1.21,1.22,.55},{8,6.53,-1.9,1.14,1.1,.41},{9.2,6.92,-2.36,1.03,1.04,.23},{10,7.03,-2.54,.73,.75,.18},{10.4,7,-2.62,.04,.1,.12}},skin);
  float end=bare?-25.5f:-3.8f;
  vector<Ring> sleeve;
  for(float x=-96;x<end-5;x+=.5f){
   float f=sat((end-x-5)/22),rad=4.62f+2.28f*sinf(f*1.67f)+max(0.f,-x-26)*.028f;
   sleeve.push_back({x,-.00055f*x*x,-.073f*x,rad,rad});
  }
  float rad=bare?6.69f:4.48f;
  sleeve.push_back({end-5,0,-end*.07f,rad,rad});sleeve.push_back({end-4.3f,0,-end*.07f,rad*.84f,rad*.84f});
  sleeve.push_back({end-4.25f,0,-end*.07f,2,2});
  tube(sleeve,rgb(clothing),2);
  vector<Ring> cuff;
  for(float x=end-5.5;x<end;x+=.65){
   float f=(x-end+5.5f)/5.5f;
   cuff.push_back({x,0,-end*.06f,rad*(.93f-.08f*f),rad*(.92f-.19f*f)});
  }
  cuff.push_back({end,0,-end*.06f,rad*.8f,rad*.7f});
  cuff.push_back({end-.1f,0,-end*.06f,rad*.54f,rad*.46f});
  tube(cuff,rgb(clothing)*.87f,3);
 }
};
void place(int test,float t){
 faces.clear();
 float r=smooth((t-.028)/.377)-smooth((t-.63)/.36);
 float ease=sin(t*PI),wiggle=sinf(PI*2*t),close=smooth((t-.3)/.22)-smooth((t-.55)/.25);
 if(test==0){
  Hand a({-50+23*r+wiggle,-115+68*r,116-16*r+4*wiggle},1.22+.08f*wiggle,-.123,.12f+.11f*wiggle,close*.34f);
  a.build(0x2b4c62);
 }else if(test==1){
  // board carried past the front edge
  float x=-173+346*smooth(t);
  Hand a({x,-67+2*wiggle,99+1.1f*cosf(10*t)},.035,-.036,.06,0);
  a.box({0,0,0},{91,10.5,2.7},rgb(0xdfb478),1);
  Hand b({x+19,-78+2*wiggle,105+1.1f*cosf(10*t)},1.54,-.185f,.09,.25);b.build(0x6b796d,true);
 }else if(test==2){
  // small piece of stock falls onto the strip, then bounces and settles
  float z=t-.09f,f=max(0.f,z),y=max(0.f,z-.38f);
  float h=154.f-490.5f*f*f;
  if(z>.38f)h=83.15f+max(0.f,69*y-490.5f*y*y);
  float yaw=.67+min(.48f,f)*1.7;
  Hand a({64.8f,-29.f+min(f,.48f)*20,max(84.4f,h+1.25f)},yaw,0,0,0);
  if(z>=0)a.box({0,0,0},{13,5.4,1.6},rgb(0xdca46a),1);
 }else if(test==3){
  Hand a({132-76*r,-38+14*r,116-14*r+wiggle*3},2.978-.12f*wiggle,-.17,-.14,close*.4f);
  a.build(0x824627,true);
 }else if(test==4){
  Hand a({-124+76*r,-52+29*r,119-15*r+wiggle*1.5f},.32,-.18,.17,close*.24f);
  a.build(0x3c4840);
  Hand b({133-88*r,-59+31*r,121-18*r+wiggle*3},2.76,-.2,-.19,close*.25f);
  b.build(0x865038);
 }
}
struct Cam{
 V eye,forward,right,up;int W,H;float lens;
 vector<float> shadow,z,blur;
 vector<V> color;
 Cam(bool overhead){
  eye=overhead?V{0,0,289}:V{147,-206,181};forward=overhead?Z*(-1):(V{0,0,98}-eye).unit();
  right=overhead?X:forward.cross(Z).unit();up=right.cross(forward);
  W=overhead?768:1152;H=overhead?432:864;lens=(overhead?28.8f:43.f)*W/36.f;
  shadow.resize(W*H);blur.resize(W*H);z.resize(W*H);color.resize(W*H);
 }
 V proj(V p){
  V d=p-eye;float depth=max(.2f,d.dot(forward));
  return {W*.5f+d.dot(right)*lens/depth,H*.5f-d.dot(up)*lens/depth,depth};
 }
 struct Node {V p,c;};
 Node vert(Vertex a,bool sh){
  if(sh){
   float h=a.p.z-(fabs(a.p.x)<55&&fabs(a.p.y)<41?92.f:83.6f);
   return {proj({a.p.x+max(0.f,h)*.48f,a.p.y+h*.14f,a.p.z-h}),{}};
  }
  V L=V{-.92,-.27,1}.unit(),D=(eye-a.p).unit();
  float l=a.n.dot(L),spec=powf(max(0.f,a.n.dot((L+D).unit())),23.f);
  float br=.62f+.31f*max(l,-.35f)+.125f*a.n.z+.065f*max(a.n.dot(V{.5,-.7,.5}),0.f);
  float shine=spec*20+10*powf(1-fabs(a.n.dot(D)),3.f);
  return {proj(a.p),a.c*br+V{shine,shine,shine}};
 }
 void draw(Face& f,bool sh){
  auto a=vert(f.a,sh),b=vert(f.b,sh),c=vert(f.c,sh);
  V u=b.p-a.p,v=c.p-a.p;
  float det=u.x*v.y-u.y*v.x;if(fabsf(det)<.00001f)return;
  int x0=max(0,int(floorf(min({a.p.x,b.p.x,c.p.x})))),x1=min(W-1,int(ceilf(max({a.p.x,b.p.x,c.p.x}))));
  int y0=max(0,int(floorf(min({a.p.y,b.p.y,c.p.y})))),y1=min(H-1,int(ceilf(max({a.p.y,b.p.y,c.p.y}))));
  float inv=1/det;
  for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
   float dx=x+.5f-a.p.x,dy=y+.5f-a.p.y;
   float s=(dx*v.y-dy*v.x)*inv,t=(dy*u.x-dx*u.y)*inv;
   if(s<-.00001f||t<-.00001f||s+t>1.00001f)continue;
   int k=y*W+x;
   if(sh){shadow[k]=1;continue;}
   float d=a.p.z+u.z*s+v.z*t;
   if(z[k]<d)continue;
   z[k]=d;
   unsigned int h=k*4435761u;h=(h^(h>>16))*2246822519u;
   float g=((h&255)/127.5f-1)*fabs(f.a.grain);
   if(f.a.grain<0)g+=9*sinf(y*3+x*.17f)+5*cosf(y*1.7+x*.16f);
   color[k]=a.c+(b.c-a.c)*s+(c.c-a.c)*t+V{g,g,g};
  }
 }
 void soften(int R){
  float f=1.f/(R*2+1);
  for(int y=0;y<H;y++){
   int k=y*W;float sum=0;
   for(int i=-R;i<W;i++){
    if(i+R<W)sum+=shadow[k+i+R];
    if(i>R)sum-=shadow[k+i-R-1];
    if(i>=0)blur[k+i]=sum*f;
   }
  }
  for(int x=0;x<W;x++){
   float sum=0;
   for(int j=-R;j<H;j++){
    if(j+R<H)sum+=blur[x+(j+R)*W];
    if(j>R)sum-=blur[x+(j-R-1)*W];
    if(j>=0)shadow[x+j*W]=sum*f;
   }
  }
 }
 void render(const uint8_t* bg,uint8_t* out){
  fill(z.begin(),z.end(),10000.f);fill(shadow.begin(),shadow.end(),0.f);
  for(auto& f:faces){draw(f,true);draw(f,false);}
  soften(W==768?5:8);
  for(int i=0;i<W*H;i++){
   int xx=i%W,yy=i/W;V ray=forward+right*((xx-W*.5f)/lens)+up*((H*.5f-yy)/lens);V loc=eye+ray*((83.6f-eye.z)/ray.z);float a=1-.35f*sat(shadow[i])*sat((71-fabsf(loc.x))*.4f)*sat((56-fabsf(loc.y))*.4f);V c=color[i];
   if(z[i]<9999){
    out[i*3]=clamp(c.x,0.f,255.f);out[i*3+1]=clamp(c.y,0.f,255.f);out[i*3+2]=clamp(c.z,0.f,255.f);
   }else for(int j=0;j<3;j++)out[i*3+j]=roundf(bg[i*3+j]*a);
  }
 }
};
extern "C" void animate(int k,float t, const uint8_t* top,const uint8_t* side,uint8_t* ot,uint8_t* os){
 static Cam a(true),b(false);place(k,t);
 a.render(top,ot);b.render(side,os);
}
