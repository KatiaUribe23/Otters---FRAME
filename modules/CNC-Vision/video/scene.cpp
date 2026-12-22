// Original orthographic two-camera 3D rasterizer. Dimensions in cm.
#include <cmath>
#include <algorithm>
#include <vector>
#include <cstdint>
using namespace std;
struct V {
 float x,y,z;
 V operator+(V b)const{return {x+b.x,y+b.y,z+b.z};}
 V operator-(V b)const{return {x-b.x,y-b.y,z-b.z};}
 V operator*(float m)const{return {x*m,y*m,z*m};}
 float dot(V b)const{return x*b.x+y*b.y+z*b.z;}
 V cross(V b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
 V unit()const{return *this*(1.f/sqrtf(dot(*this)+1.e-12f));}
};
V col(int c){return V{float(c>>16&255),float(c>>8&255),float(c&255)};}
const V X{1,0,0},Y{0,1,0},Z{0,0,1},zero{0,0,0};
constexpr float pi=3.14159265f;
struct Point {V p,c;};
struct RGB{unsigned char r,g,b;};
unsigned char byteval(float v){return min(255.f,max(0.f,v));}
struct Scene{
 V right,up,eye,origin,ex,ey;
 int w,h;
 float zoom;
 vector<RGB> rgb,base;
 vector<float> depth,zbase;
 V light=V{-0.4f,-0.55f,0.95f}.unit();
 Scene(bool side):w(768),h(side?576:432),rgb(w*h),depth(w*h,-1000) {
  eye=side?V{0.62,-1,0.82}.unit():Z;
  right=side?Z.cross(eye).unit():X;
  up=eye.cross(right);
  origin=zero;ex=X;ey=Y;
  zoom=side?3.78f:10.f/3.f;
  for(int j=0;j<h;j++)for(int i=0;i<w;i++){
    float a=1.f-0.5f*powf((i-w*.5f)/w,2)-.45f*powf((j-h*.5f)/h,2);
    rgb[j*w+i]={byteval(32*a),byteval(44*a),byteval(55*a)};
  }
  table();
  base=rgb;zbase=depth;
 }
 V project(V p){
  return {w*.5f+zoom*p.dot(right),h*.5f-zoom*(p.dot(up)+(h==576?4.f:0.f)),p.dot(eye)};
 }
 Point point(V p,V n,V color){
  float diff=max(0.f,n.dot(light)),spec=max(0.f,n.dot((light+eye).unit()));
  float f=.52f+.49f*diff+.10f*n.z;
  float shin=powf(spec,24.f)*25.f;
  return {project(origin+ex*p.x+ey*p.y+Z*p.z),color*f+V{shin,shin,shin}};
 }
 void tri(Point a,Point b,Point c){
  V d=b.p-a.p,e=c.p-a.p;float det=d.x*e.y-e.x*d.y;
  if(fabs(det)<.0001f)return;
  int x0=max(0,(int)floorf(min({a.p.x,b.p.x,c.p.x}))),x1=min(w-1,(int)ceilf(max({a.p.x,b.p.x,c.p.x})));
  int y0=max(0,(int)floorf(min({a.p.y,b.p.y,c.p.y}))),y1=min(h-1,(int)ceilf(max({a.p.y,b.p.y,c.p.y})));
  float inv=1.f/det;
  for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
   float u=x+.5f-a.p.x,v=y+.5f-a.p.y;
   float s=(u*e.y-v*e.x)*inv,t=(d.x*v-d.y*u)*inv;
   if(s<-.00001f||t<-.00001f||s+t>1.00001f)continue;
   int k=y*w+x;float z=a.p.z+s*d.z+t*e.z;
   if(z<depth[k])continue;
   depth[k]=z;
   V color=a.c+(b.c-a.c)*s+(c.c-a.c)*t;
   rgb[k]={byteval(color.x),byteval(color.y),byteval(color.z)};
  }
 }
 void face(V p,V u,V v,V n,V c){
  if(n.dot(eye)<.00001f)return;
  auto a=point(p-u-v,n,c),b=point(p+u-v,n,c),d=point(p-u+v,n,c),q=point(p+u+v,n,c);
  tri(a,b,d);tri(b,q,d);
 }
 void box(float x,float y,float z,float l,float b,float h,int color){
  V p{x,y,z},u=X*(l*.5f),v=Y*(b*.5f),t=Z*(h*.5f),c=col(color);
  face(p+t,u,v,Z,c);face(p+u,v,t,ex,c);face(p-u,v,t,ex*(-1),c);
  face(p+v,u,t,ey,c);face(p-v,u,t,ey*(-1),c);
 }
 void cyl(float x,float y,float z,float r,float l,int color){
  V p{x,y,z},c=col(color);Point mid=point(p+Z*(l/2),Z,c);
  for(int i=0;i<24;i++){
   float a=i*pi/12,b=(i+1)*pi/12;
   V f=p+V{cosf(a),sinf(a),0}*r,g=p+V{cosf(b),sinf(b),0}*r,n=ex*cosf(a)+ey*sinf(a),m=ex*cosf(b)+ey*sinf(b);
   auto A=point(f+Z*(l/2),n,c),B=point(g+Z*(l/2),m,c),C=point(g-Z*(l/2),m,c),D=point(f-Z*(l/2),n,c);
   tri(A,B,C);tri(C,D,A);tri(mid,point(f+Z*(l/2),Z,c),point(g+Z*(l/2),Z,c));
  }
 }
 void ball(float x,float y,float z,float a,float b,float c,int color,float angle=0){
  V U=X*cosf(angle)+Y*sinf(angle),T=Y*cosf(angle)-X*sinf(angle);
  Point prev[17],cur[17];
  for(int j=0;j<=10;j++){
   float t=pi*(j/10.f-.5f);
   for(int i=0;i<=16;i++){
    float q=i*pi/8,dx=cosf(q)*cosf(t),dy=sinf(q)*cosf(t),dz=sinf(t);
    V n=U*(dx/a)+T*(dy/b)+Z*(dz/c);
    cur[i]=point(V{x,y,z}+U*(a*dx)+T*(b*dy)+Z*(c*dz),(ex*n.x+ey*n.y+Z*n.z).unit(),col(color));
    if(j&&i){tri(prev[i-1],prev[i],cur[i]);tri(prev[i-1],cur[i],cur[i-1]);}
   }
   copy(cur,cur+17,prev);
  }
 }
 void table(){
  for(int x:{-54,54})for(int y:{-39,39}){
   box(x,y,-42,8,8,72,0x677782);box(x,y,-77,11,11,3,0x151b22);
   box(x+2,y-4.1,-40,1.2,.2,65,0x293849);
  }
  box(0,0,-24,113,83,8,0x344d62);
  box(0,0,-6,121,91,11,0x516375);
  box(0,-45.65,-5.7,117,.5,5,0x1f2834);
  box(0,-46,-5.7,85,.3,.7,0xe89141);
  box(0,0,-1,139.2,109.2,1.5,0x1a2228);
  for(int i=-29;i<29;i++)for(int j=-23;j<23;j++){
   float x=(i+.5f)*2.4f,y=(j+.5f)*2.4f;
   if(fabs(x)>60||fabs(y)>45)
    box(x,y,-.12,2.401,2.401,.2,((i+j)&1)?0x94e4d1:0x0b302e);
  }
  for(int i=-10;i<=10;i++){
   box(0,4*i,0,119,3.78,.45,i%2?0x92a2ad:0x899ca8);
   box(0,4*i+1.4,.25,119,.19,.07,0xbac7cc);
  }
  for(int y:{-43,43}){
   box(0,y,1.5,120,4,3,0x253443);box(0,y,3,120,1.6,1.2,0xc0c7ca);
   for(int x=-56;x<=56;x+=8)cyl(x,y,3.65,.52,.2,0x3f4c5d);
  }
  box(0,0,1,86,56,1.6,0x7f512d);
  box(0,0,1.89,85,55,.3,0xd7a86d);
  for(int i=-26;i<27;i+=2)box(0,i,2.06,84,.12,.03,0xbf925e);
  for(int dir:{-1,1}){
   box(0,dir*19,2.12,64,.8,.1,0x946233);box(dir*32,0,2.12,.8,38,.1,0x946233);
   for(int side:{-1,1}){
    box(dir*39,side*28,2.8,5,10,1.8,0x344760);
    cyl(dir*39,side*29,4,1.35,1.3,0xaabac3);
    cyl(dir*39,side*29,4.7,.6,.2,0x364656);
   }
  }
 }
 void gantry(float x,float y){
  for(int s:{-1,1}){
   box(x,s*42,18,11,5,30,0x273a4a);
   box(x,s*42,5,16,6,4,0xf7a838);
   box(x,s*44.6,19,4,.3,24,0x738899);
  }
  box(x,0,32,8,90,10,0x465a68);box(x,0,37,9,91,1.4,0xa1b1bc);
  for(int i:{-1,1}){
   box(x+i*2.6,0,37.8,.7,90,.35,0x2a3d4d);
   box(x-4.2,0,32+i*3,.8,85,.6,0xcad0d8);
  }
  box(x-4.7,y,29,4,15,20,0x27384a);
  box(x-7.5,y,27,4,12,13,0xed8d23);
  cyl(x-10,y,24,4.5,21,0xa6b6c3);
  cyl(x-10,y,31,4.7,4.4,0xe48e22);
  cyl(x-10,y,35,4.25,2,0x233344);
  for(int i=-2;i<3;i++)box(x-10+i*1.1,y,36.1,.53,5,.2,0x556877);
  cyl(x-10,y,12,2.7,5,0x1e2a37);cyl(x-10,y,7,.6,5,0xb3c5d5);
 }
 void arm(V tip,V axis,int color,int sleeve){
  origin=tip;ex=axis;ey=Z.cross(ex);
  // forearm, rolled cuff, palm, four fingers and an opposed thumb
  ball(-95,0,2,62,7.5,7.4,sleeve);
  ball(-51,0,1,33,6.65,6.8,sleeve);
  ball(-28,0,.45,10.5,5.3,5.5,sleeve);
  ball(-22,0,0,3.9,5.4,5.3,0x182433);
  ball(-18.7,0,0,4.1,4.7,4.1,color);
  ball(-13.1,0,0,7.2,4.95,3.15,color);
  for(int i=0;i<4;i++){
   float l[4]={6.6,8.6,8.95,8.2};float extent=l[i];
   ball(-9.1f+extent/2,(i-1.5f)*2.28f,-.35f,extent/2+.5f,1.19,1.3,color,(i-1.5f)*.047f);
   ball(-8.4,(i-1.5)*2.12,.4,2,1.2,1.47,color);
  }
  ball(-11.8,4.87,-.42,4.93,1.72,1.91,color,.55);
  ball(-8.1,6.87,-1.05,2.6,1.39,1.5,color,.19);
  origin=zero;ex=X;ey=Y;
 }
 void render(int test,float time){
  rgb=base;depth=zbase;
  float a=clamp((time-.05f)*2.2f,0.f,1.f),b=clamp((time-.59f)*2.5f,0.f,1.f);
  float s=.5f*(cosf(b*pi)-cosf(a*pi));
  float x=23+10*sinf(6*time),y=-14+26*time;
  if(test==3){x=42*cosf(time*6);y=24*sinf(time*6);}
  gantry(x,y);
  if(test==0||test==6)arm({-95+64*s,0,12},X,0x28b6ef,0x1f5787);
  if(test==1||test==4)arm({-16,-80+61*s,12},Y,0xff9030,0x89613c);
  if(test==2)arm({96-60*s,19,15},X*(-1),0x303540,0x596273);
  if(test==4)arm({-32,83-65*s,12},Y*(-1),0x35c7e7,0x127599);
  if(test==5){
   V ctr=project({-96+72*s,0,0});
   for(int j=0;j<h;j++)for(int i=0;i<w;i++){
    float d=(i-ctr.x)*(i-ctr.x)*.00020f+(j-ctr.y)*(j-ctr.y)*.000055f;
    float k=1-.57f*clamp(2.f-d,0.f,1.f);
    auto &p=rgb[j*w+i];p={byteval(k*p.r),byteval(k*p.g),byteval(k*p.b)};
   }
  }
  if(test==6){
    box(-69,0,24,51,32,2,0x657588);
    for(int i=-12;i<=12;i+=4)box(-69,i,25.25,46,1,.5,0x445366);
    box(-44,0,25,2,32,2,0xf49d37);
  }
  if(h==432&&test==7&&time>.31f) fill(rgb.begin(),rgb.end(),RGB{7,12,18});
 }
};
extern "C" void render(int side,int test,float time,unsigned char* rgb,unsigned char* luma){
 static Scene main(false),angle(true);
 auto &s=side?angle:main;
 s.render(test,time);
 copy((uint8_t*)s.rgb.data(),(uint8_t*)(s.rgb.data()+s.rgb.size()),rgb);
 if(!side)for(int i=0;i<s.w*s.h;i++){
  auto p=s.rgb[i]; luma[i]=(77*p.r+150*p.g+29*p.b)>>8;
 }
}
