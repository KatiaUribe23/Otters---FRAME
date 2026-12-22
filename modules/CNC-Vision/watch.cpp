// Local change detector for visual experiments. No machine-control outputs.
#include <cstdint>
#include <vector>
#include <cstring>
#ifdef __aarch64__
#include <arm_neon.h>
#endif

namespace {
using byte = uint8_t;
constexpr int W=16, H=8;
struct alignas(16) Tile {
    byte ref[H][W], mask[H][W];
    int x, y;
    int8_t dx[H][W],dy[H][W],sign[H][W];
};
struct Detector {
    int width, height, delta, minimum;
    bool pattern;
    int pairs=0;
    std::vector<Tile> tiles;
    Detector(const byte* ref, const byte* mask, int w, int h, int d, int m, bool check)
        :width(w),height(h),delta(d),minimum(m),pattern(check) {
        for(int y=0;y<h;y+=H) for(int x=0;x<w;x+=W) {
            Tile t{};
            t.x=x; t.y=y;
            int n=0;
            for(int row=0;row<H;row++) {
                int k=(y+row)*w+x;
                std::memcpy(t.ref[row],ref+k,W);
                for(int i=0;i<W;i++) {
                    t.mask[row][i]=mask[k+i]!=0;
                    n+=t.mask[row][i];
                    if(!check || !mask[k+i]) continue;
                    // Precompute one high contrast neighbour. Unpaired pixels use raw change.
                    for(int dist : {1,2,3,4,6,8,10}) {
                        bool found=false;
                        for(int dir=0;dir<4;dir++) {
                            int dx=dir==0?dist:dir==1?-dist:0;
                            int dy=dir==2?dist:dir==3?-dist:0;
                            int u=x+i+dx,v=y+row+dy;
                            if(u<0||u>=w||v<0||v>=h||!mask[v*w+u]) continue;
                            int contrast=int(ref[k+i])-int(ref[v*w+u]);
                            if(contrast>=75||contrast<=-75) {
                                t.dx[row][i]=dx; t.dy[row][i]=dy;
                                t.sign[row][i]=contrast>0?1:-1; ++pairs; found=true; break;
                            }
                        }
                        if(found) break;
                    }
                }
            }
            if(n) tiles.push_back(t);
        }
    }
    int scan(const byte* frame,int stride) const {
        // Any qualifying tile triggers on this frame. Return top-left offset.
        for(const auto& t:tiles) {
            const auto p = frame+t.y*stride+t.x;
#ifdef __aarch64__
            const auto cutoff = vdupq_n_u8(delta);
            auto total=vdupq_n_u8(0);
            for(int r=0;r<H;r++) {
                auto diff=vabdq_u8(vld1q_u8(p+r*stride),vld1q_u8(t.ref[r]));
                total=vaddq_u8(total,vandq_u8(vcgeq_u8(diff,cutoff),vld1q_u8(t.mask[r])));
            }
            int changes=vaddvq_u8(total); // at most 128
#else
            int changes=0;
            for(int r=0;r<H;r++) for(int i=0;i<W;i++) {
                int d=int(p[r*stride+i])-int(t.ref[r][i]);
                changes+=t.mask[r][i] & int(d>=delta || d<=-delta);
            }
#endif
            if(changes<minimum) continue;
            if(!pattern) return t.y*width+t.x;
            // A brightness change that preserves the expected polarity and
            // sufficient contrast need not count as an occlusion.
            int lost=0;
            for(int r=0;r<H;r++) for(int i=0;i<W;i++) {
                if(!t.mask[r][i]) continue;
                const auto q=p+r*stride+i;
                const int a=t.ref[r][i], d=int(*q)-a;
                if(d<delta && d>-delta) continue;
                int dx=t.dx[r][i],dy=t.dy[r][i];
                if(dx||dy) {
                    int c=int(*q)-int(q[dy*stride+dx]);
                    if(c*t.sign[r][i]>=12) continue;
                }
                if(++lost>=minimum) return t.y*width+t.x;
            }
        }
        return -1;
    }
};
}
extern "C" {
void* watch_create(const byte* ref,const byte* mask,int w,int h,int d,int m,int pattern) noexcept {
    if(!ref||!mask||w<=0||h<=0||w%W||h%H||w>4096||h>4096||d<1||d>255||m<1||m>128) return nullptr;
    try {return new Detector(ref,mask,w,h,d,m,pattern!=0);} catch(...) {return nullptr;}
}
int watch_paired(const Detector* ctx) {return ctx ? ctx->pairs : 0;}
void watch_free(Detector* ctx) {delete ctx;}
int watch_scan(Detector* ctx,const byte* frame,int stride) {
    if(!ctx||!frame||stride<ctx->width||stride>65536) return -2;
    return ctx->scan(frame,stride);
}
}
