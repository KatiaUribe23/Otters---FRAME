// Markerless hand-entry detector. Compares a border band with its own learned
// picture, throws away chip-sized changes, and reports an object that comes in
// from the outer line. No output pins here: see handstop.py and pico/main.py.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <utility>
#include <vector>
using u8=uint8_t; using u16=uint16_t;

struct Params { int w,h; float mmpp; int ty,tc,shadow_pct,bright_pct; float finger_mm,edge_mm,reach_mm,min_mm2,strong_mm2,area_mm2; int confirm,tick,frozen; };
struct Result { int code,x,y; float area,depth; float gain; int changed; };
enum { CLEAR=0, REACH=1, LARGE=2, DRIFT=3, LIGHT=4, FROZEN=5 };

static void blur(const u8* s,int st,int w,int h,u8* d,std::vector<u16>& t){   // 1-2-1 both ways
    t.resize(w);
    for(int y=0;y<h;y++){
        const u8*a=s+std::max(0,y-1)*st,*b=s+y*st,*c=s+std::min(h-1,y+1)*st; u16* q=t.data(); u8* o=d+y*w;
        for(int x=0;x<w;x++) q[x]=u16(a[x]+2*b[x]+c[x]);
        for(int x=1;x<w-1;x++) o[x]=u8((q[x-1]+2*q[x]+q[x+1]+8)>>4);
        o[0]=u8((3*q[0]+q[1]+8)>>4); o[w-1]=u8((3*q[w-1]+q[w-2]+8)>>4);
    }
}

struct Img { std::vector<u8> y,u,v; };
struct Ctx {
    Params p; int w,h,cw,ch,k,need,gap;
    std::vector<u8> ev,mx,depth,ty,tc,fg,seed,lab,hold,cnt; Img now,bg,anchor,last;
    std::vector<int> probe; std::vector<std::vector<std::pair<int,int>>> span; std::vector<u16> rt,rc; std::vector<u16> tmp; std::vector<int> sat;
    std::vector<u8> gb,row,cmap; int streak=0,frames=0,same=0; uint64_t hash=0; Result r{};
    Ctx(const Params& q):p(q),w(q.w),h(q.h),cw(q.w/2),ch(q.h/2){
        size_t n=size_t(w)*h; for(auto* a:{&ev,&mx,&ty,&tc,&fg,&seed,&lab,&hold,&cnt}) a->assign(n,0);
        for(auto* i:{&now,&bg,&anchor,&last}){i->y.assign(n,0);i->u.assign(n/4,128);i->v.assign(n/4,128);}
        // a finger of width f, at any angle, contains a square of side f/sqrt(2)
        k=std::max(3,int(p.finger_mm/1.414f/p.mmpp)); need=int(std::ceil(.8f*k*k)); gap=std::max(2,int(8/p.mmpp));
        gb.resize(w);cmap.assign(size_t(cw)*ch,0);row.resize(w);sat.assign(size_t(w+1)*(h+1),0);
    }
    void take(const u8* b,int st,Img& o){
        blur(b,st,w,h,o.y.data(),tmp);
        const u8* c=b+size_t(h)*st; int cs=st/2;
        for(int y=0;y<ch;y++){ std::memcpy(&o.u[size_t(y)*cw],c+size_t(y)*cs,cw); std::memcpy(&o.v[size_t(y)*cw],c+size_t(ch+y)*cs,cw); }
    }
    float gain(const Img& f,const Img& b){
        int hist[256]={},n=0;
        for(int i:probe) if(b.y[i]>40){ hist[std::min(255,(f.y[i]*100+b.y[i]/2)/b.y[i])]++; n++; }
        if(n<50) return 1;
        int s=0,i=0; while(i<255&&(s+=hist[i])*2<n) i++; return i/100.f;
    }
    void plan(){       // per row, only the stretches that contain border pixels
        span.assign(h,{}); rt.resize(ty.size()); rc.resize(tc.size());
        for(size_t i=0;i<ty.size();i++){ rt[i]=u16(1024/std::max<int>(4,ty[i])); rc[i]=u16(1024/std::max<int>(4,tc[i])); }
        for(int y=0;y<h;y++) for(int x=0;x<w;x++) if(depth[size_t(y)*w+x]){
            int l=std::max(0,x-4)&~1, r=std::min(w,x+6)&~1; auto& v=span[y];
            if(!v.empty()&&l<=v.back().second+16) v.back().second=std::max(v.back().second,r); else v.push_back({l,r}); }
    }
    int foreground(const Img& f,const Img& b,float g){
        const u16 gi=u16(g*128+.5f), keep=u16(100-p.shadow_pct),up=u16(100+p.bright_pct); int total=0;
        for(int y=0;y<h;y++) for(auto [l,r]:span[y]){
            const int n=r-l; const size_t at=size_t(y)*w+l, c=size_t(y/2)*cw+l/2;
            const u8 *__restrict d=&depth[at],*__restrict F=&f.y[at],*__restrict B=&b.y[at],*__restrict T=&ty[at],*__restrict C=&tc[at];
            const u16 *__restrict RT=&rt[at],*__restrict RC=&rc[at]; u8 *__restrict o=&fg[at],*__restrict E=&ev[at],*__restrict m=&cmap[c],*__restrict G=gb.data(),*__restrict R=row.data();
            const u8 *__restrict fu=&f.u[c],*__restrict fv=&f.v[c],*__restrict bu=&b.u[c],*__restrict bv=&b.v[c];
            for(int x=0;x<n;x++) G[x]=u8(std::min<u16>(255,u16(B[x]*gi)>>7));
            // colour difference after allowing for the brightness change, so a shadow keeps its colour and a hand does not
            for(int x=0;x<n/2;x++){ float t=std::min(1.3f,std::max(.4f,(F[2*x]+1.f)/(B[2*x]+1.f)));
                float e=std::fabs(fu[x]-128.f-t*(bu[x]-128.f))+std::fabs(fv[x]-128.f-t*(bv[x]-128.f)); m[x]=u8(int(std::min(255.f,e))); }
            for(int x=0;x<n/2;x++) R[2*x]=R[2*x+1]=m[x];
            unsigned s=0;
            for(int x=0;x<n;x++){
                u16 q=u16(F[x]>G[x]?F[x]-G[x]:G[x]-F[x]); u16 lit=u16((u16(F[x]*100u)>u16(G[x]*up))|(u16(F[x]*100u)<u16(G[x]*keep)));   // 0 when it could be a shadow arriving or leaving
                u16 z=u16((d[x]!=0)&((lit&(q>T[x]))|(R[x]>C[x]))); o[x]=u8(z); s+=z;
                u16 e1=u16(u16(q*lit*RT[x])>>8),e2=u16(u16(R[x]*RC[x])>>8); E[x]=u8(std::min<u16>(255,std::max(e1,e2)));
            }
            total+=int(s);
        }
        if(total){ halo(); shadows(f,b); }
        return total;
    }
    // A bright chip leaks into its neighbours and looks finger-sized. Keep only pixels with at least 45 % of the
    // strongest change nearby: a chip shrinks to its true size, the inside of a hand is unaffected.
    void halo(){
        for(int y=0;y<h;y++) for(auto [l,r]:span[y]){ const u8* __restrict e=&ev[size_t(y)*w]; u8* __restrict o=&mx[size_t(y)*w];
            for(int x=std::max(2,l);x<std::min(w-2,r);x++) o[x]=std::max(std::max(std::max(e[x-2],e[x-1]),std::max(e[x+1],e[x+2])),e[x]); }
        for(int y=0;y<h;y++) for(auto [l,r]:span[y]){ auto at=[&](int k){return &mx[size_t(std::min(h-1,std::max(0,y+k)))*w];};
            const u8 *__restrict a=at(-2),*__restrict b=at(-1),*__restrict c=at(0),*__restrict d=at(1),*__restrict e=at(2); u8* __restrict F=&fg[size_t(y)*w]; const u8* __restrict E=&ev[size_t(y)*w];
            for(int x=l;x<r;x++){ u8 m=std::max(std::max(std::max(a[x],b[x]),std::max(d[x],e[x])),c[x]); F[x]&=u8(u16(E[x]*100u)>=u16(m*45u)); } }
    }
    // A darker 8x8 patch is only excused when the surface's own texture is still visible in it.
    void shadows(const Img& f,const Img& b){
        for(int y=0;y+8<=h;y+=8) for(int x=0;x+8<=w;x+=8){
            int n=0; for(int j=0;j<8;j++){uint64_t v;std::memcpy(&v,&fg[size_t(y+j)*w+x],8);n+=__builtin_popcountll(v);}
            if(n<8) continue;
            double sf=0,sb=0,ff=0,bb=0,fb=0; int dc=0;
            for(int j=0;j<8;j++) for(int i=0;i<8;i++){ size_t t=size_t(y+j)*w+x+i; double A=f.y[t],B=b.y[t]; sf+=A;sb+=B;ff+=A*A;bb+=B*B;fb+=A*B; }
            for(int j=0;j<4;j++) for(int i=0;i<4;i++) dc+=cmap[size_t(y/2+j)*cw+x/2+i];
            double vf=ff-sf*sf/64,vb=bb-sb*sb/64,cv=fb-sf*sb/64,ratio=sf/std::max(1.,sb);
            if(ratio>.35&&ratio<1&&dc<16*p.tc&&vf>64*25&&cv>.88*std::sqrt(vf*vb)) for(int j=0;j<8;j++) std::memset(&fg[size_t(y+j)*w+x],0,8);
        }
    }
    // Drop chips (nothing finger-wide and solid), join what is left, apply the two entry rules.
    int judge(int k,float reach,float area,Result& out){
        const int need=int(std::ceil(.8f*k*k)); std::fill(seed.begin(),seed.end(),0); int y0=h,y1=-1,ns=0;
        for(int y=0;y<h;y++) if(std::memchr(&fg[size_t(y)*w],1,w)){y0=std::min(y0,y);y1=y;}
        if(y1-y0+1<k) return CLEAR;
        std::fill(sat.begin()+size_t(y0)*(w+1),sat.begin()+size_t(y0+1)*(w+1),0);
        for(int y=y0;y<=y1;y++){ int s=0; const int*a=&sat[size_t(y)*(w+1)]; int*b=&sat[size_t(y+1)*(w+1)]; b[0]=0; const u8* q=&fg[size_t(y)*w];
            for(int x=0;x<w;x++){s+=q[x];b[x+1]=a[x+1]+s;} }
        for(int y=y0;y+k<=y1+1;y++){ const int*a=&sat[size_t(y)*(w+1)],*b=&sat[size_t(y+k)*(w+1)]; u8* o=&seed[size_t(y+k/2)*w+k/2]; const u8* d=&depth[size_t(y+k/2)*w+k/2];
            for(int x=0;x+k<=w;x++) if(b[x+k]-b[x]-a[x+k]+a[x]>=need&&d[x]){o[x]=1;ns++;} }
        if(!ns) return CLEAR;
        const float half=k*p.mmpp/2; std::fill(lab.begin(),lab.end(),0); std::vector<int> st,all; int code=CLEAR;
        for(int y=y0;y<=y1;y++) for(int x=0;x<w;x++){
            int i=y*w+x; if(!seed[i]||lab[i]) continue;
            all.clear(); st.assign(1,i); lab[i]=1; int lo=255,hi=0,at=i;
            while(!st.empty()){ int c=st.back(); st.pop_back(); all.push_back(c); int d=depth[c]; if(d<lo)lo=d; if(d>hi){hi=d;at=c;}
                int cx=c%w,cy=c/w;
                for(int v=std::max(0,cy-gap);v<=std::min(h-1,cy+gap);v++) for(int u=std::max(0,cx-gap);u<=std::min(w-1,cx+gap);u++){ int q=v*w+u; if(seed[q]&&!lab[q]){lab[q]=1;st.push_back(q);} } }
            float A=all.size()*p.mmpp*p.mmpp; bool edge=lo<=p.edge_mm+half;
            if(edge) for(int c:all) seed[c]=2;
            int kind=(edge&&hi>=reach-half&&A>=p.min_mm2)?REACH:(A>=area?LARGE:CLEAR);
            if(kind&&(!code||A>out.area)){code=kind;out.x=at%w;out.y=at/w;out.area=A;out.depth=float(hi);}
        }
        return code;
    }
    void adapt(){      // twice a second: follow light and dust, absorb settled chips, never absorb an object at the outer line
        std::fill(hold.begin(),hold.end(),0); int R=std::max(4,int(20/p.mmpp));
        for(int y=0;y<h;y++) for(int x=0;x<w;x++) if(seed[size_t(y)*w+x]==2)
            for(int v=std::max(0,y-R);v<=std::min(h-1,y+R);v++) std::memset(&hold[size_t(v)*w+std::max(0,x-R)],1,std::min(w-1,x+R)-std::max(0,x-R)+1);
        for(size_t i=0;i<fg.size();i++){ if(!depth[i]||hold[i]){cnt[i]=0;continue;}
            size_t c=(i/w/2)*cw+(i%w)/2; bool full=false; int a=now.y[i];
            if(fg[i]){ cnt[i]=std::abs(a-last.y[i])<8?std::min(250,cnt[i]+1):0; if(cnt[i]>=(seed[i]?8:3)){full=true;cnt[i]=0;} } else cnt[i]=0;
            auto go=[&](u8& b,int v){ b=full?u8(v):u8(b+(v>b)-(v<b)); };
            if(fg[i]&&!full) continue;
            go(bg.y[i],a); if(!((i/w)&1)&&!((i%w)&1)){go(bg.u[c],now.u[c]);go(bg.v[c],now.v[c]);}
        }
        last=now;
    }
    int against_anchor(const Img& f,Result& o){ float g=gain(f,anchor); if(g<.7f||g>1.35f){o.gain=g;return LIGHT;}
        foreground(f,anchor,g); int c=judge(2*k,p.reach_mm,1e9f,o); return c?DRIFT:CLEAR; }
    int scan(const u8* b,int st){
        r=Result{}; frames++;
        uint64_t q=1469598103934665603ull; for(size_t j=0;j<probe.size();j++) q=(q^b[size_t(probe[j]/w)*st+probe[j]%w])*1099511628211ull;
        same=q==hash?same+1:0; hash=q; if(same>=p.frozen) return r.code=FROZEN;
        take(b,st,now); float g=gain(now,bg); r.gain=g; if(g<.7f||g>1.35f) return r.code=LIGHT;
        r.changed=foreground(now,bg,g); int c=CLEAR;
        if(r.changed>=need) c=judge(k,p.reach_mm,p.area_mm2,r); else std::fill(seed.begin(),seed.end(),0);
        streak=c?streak+1:0; if(c&&(r.area>=p.strong_mm2||streak>=p.confirm)) return r.code=c;
        if(frames%p.tick==0) adapt(); else if(frames%p.tick==p.tick/2) return r.code=against_anchor(now,r);
        return r.code=CLEAR;
    }
};
extern "C" {
Ctx* hs_create(const Params* p,const u8* ref,const u8* noise,const u8* depth){
    if(!p||p->w<64||p->h<64||p->w%16||p->h%16||p->mmpp<=0||p->tick<4||p->confirm<1) return nullptr;
    auto* c=new Ctx(*p); size_t n=size_t(p->w)*p->h; c->depth.assign(depth,depth+n); c->take(ref,p->w,c->anchor); c->bg=c->last=c->anchor;
    int w=p->w,h=p->h,seen=0; const auto& a=c->anchor.y;
    for(int y=0;y<h;y++) for(int x=0;x<w;x++){ size_t i=size_t(y)*w+x; if(!depth[i]) continue;
        int gx=x&&x<w-1?std::abs(a[i+1]-a[i-1]):0, gy=y&&y<h-1?std::abs(a[i+w]-a[i-w]):0;      // tolerate about half a pixel of vibration
        c->ty[i]=u8(std::min(90,std::max(p->ty,int(noise[i]))+(gx+gy)/3)); { int cw=c->cw,ch=c->ch,u=x/2,v=y/2,l=std::max(0,u-1),r=std::min(cw-1,u+1),t=std::max(0,v-1),b=std::min(ch-1,v+1),e=0;
          for(auto* q:{&c->anchor.u,&c->anchor.v}) e+=std::abs((*q)[v*cw+r]-(*q)[v*cw+l])+std::abs((*q)[b*cw+u]-(*q)[t*cw+u]);
          c->tc[i]=u8(std::min(90,p->tc+e/3+std::max(0,gx+gy-20)/12)); }
        if(++seen%11==0) c->probe.push_back(int(i)); }
    c->plan(); return c;
}
void hs_free(Ctx* c){delete c;}
int hs_scan(Ctx* c,const u8* b,int stride,Result* o){ if(!c||!b||stride<c->w) return -1; int k=c->scan(b,stride); if(o)*o=c->r; return k; }
// New starting picture. Refused when it differs from the setup picture by something hand-sized.
int hs_rearm(Ctx* c,const u8* mean,Result* o){ Result r{}; c->take(mean,c->w,c->now); int k=c->against_anchor(c->now,r); r.code=k; if(o)*o=r;
    if(!k){c->bg=c->last=c->now;c->streak=c->frames=c->same=0;std::fill(c->cnt.begin(),c->cnt.end(),0);} return k; }
void hs_mask(Ctx* c,u8* fg,u8* seed){ std::copy(c->fg.begin(),c->fg.end(),fg); std::copy(c->seed.begin(),c->seed.end(),seed); }
}
