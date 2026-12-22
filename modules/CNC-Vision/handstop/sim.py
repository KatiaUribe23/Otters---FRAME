"""Simulated overhead scenes for tuning and regression. Needs python3-opencv. This is not evidence about a real machine."""
import argparse
import json
import cv2
import numpy as np
from core import Detector, H, W, HERE, depth_map, noise_map, to_yuv

FPS = 120
TONES = {'skin 1 (lightest)': (236, 200, 178), 'skin 2': (222, 176, 145), 'skin 3': (198, 146, 110), 'skin 4': (160, 108, 76), 'skin 5': (112, 72, 50), 'skin 6 (darkest)': (70, 46, 36),
         'black nitrile': (34, 34, 38), 'blue nitrile': (62, 104, 176), 'leather glove': (206, 176, 128), 'grey knit glove': (150, 150, 152)}
SLEEVES = [(40, 44, 60), (190, 190, 192), (150, 60, 50), (90, 100, 84), (225, 222, 215)]
ZONE = dict(line=[[134, 38], [634, 38], [634, 392], [134, 392]], ring_mm=80, mm_per_px=2.9, blind=[[[425, 30], [610, 30], [610, 80], [425, 80]]])


def table(kind='render', seed=5):
    """Plain surfaces. 'render' is the project's workshop with its checker strips painted out in plywood."""
    rng = np.random.default_rng(seed)
    grain = cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), sigmaX=22, sigmaY=.9)
    grain = (grain/grain.std())[..., None]
    if kind == 'render':
        im = cv2.cvtColor(cv2.imread(str(HERE.parent/'studio/table.png')), cv2.COLOR_BGR2RGB).astype(np.float32)
        ply = np.array([196, 160, 118], np.float32)+4*grain
        for x0, y0, x1, y1 in [(173, 50, 597, 77), (173, 355, 597, 384), (173, 77, 197, 356), (571, 77, 597, 356)]:
            part = im[y0:y1, x0:x1]
            sat = part.max(-1)-part.min(-1)
            keep = cv2.dilate(((sat > 125) & (part.mean(-1) > 60)).astype(np.uint8), np.ones((5, 5)))[..., None] > 0
            im[y0:y1, x0:x1] = np.where(keep, part, ply[y0:y1, x0:x1])
        return im
    base = {'mdf': (168, 134, 100), 'plywood': (206, 172, 130), 'black rubber': (46, 46, 48), 'blue tape': (30, 82, 150), 'aluminium': (158, 161, 164)}[kind]
    return np.array(base, np.float32)+{'plywood': 5, 'aluminium': 5}.get(kind, 2.5)*grain


class Machine:
    """The project's router, cut out of its overhead picture and driven: gantry in Y, head in X, hose, moving shadow."""
    def __init__(self, base):
        self.gantry = base[110:166, 168:602].copy()
        self.head = base[153:207, 416:486].copy()
        self.gantry[42:56, 240:320] = self.gantry[42:56, 150:230]             # beam behind the head
        self.gantry[:56, 312:384] = self.gantry[:56, 30:102]; self.gantry[:22, 312:384] = 40   # the old hose
        g = self.gantry
        self.ga = np.ones(g.shape[:2], np.float32)
        self.ga[:3] = 0; self.ga[53:, 24:-26] = 0
        self.ga[:24, :26] *= (g[:24, :26].max(-1)-g[:24, :26].min(-1) > 60)
        self.ga[:24, -28:] *= (g[:24, -28:].max(-1)-g[:24, -28:].min(-1) > 60)
        self.hm = np.zeros(self.head.shape[:2], np.float32); self.hm[3:-3, 3:-3] = 1
        bed = base.copy()
        bed[108:212, 168:602] = base[212:216, 168:602].mean(0)
        hose = np.zeros((H, W), np.uint8); cv2.rectangle(hose, (486, 0), (592, 110), 255, -1)
        dark = ((base.mean(-1) < 95) & (np.indices((H, W))[0] < 76)).astype(np.uint8)*255 & hose
        bed = cv2.inpaint(np.clip(bed, 0, 255).astype(np.uint8), cv2.dilate(dark, np.ones((7, 7))), 5, cv2.INPAINT_TELEA).astype(np.float32)
        self.bed, self.cut = bed, bed.copy()
        self.yy, self.xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def where(self, t, mm=2.9):
        """Raster toolpath: X at 150 mm/s, Y stepping, with a gantry rapid now and then."""
        x = 385+110*(2/np.pi)*np.arcsin(np.sin(t*150/mm/110*np.pi/2))
        y = 205+62*np.sin(t*.9)
        return x, y

    def image(self, t, ground, spin=True):
        cx, cy = self.where(t)
        im = ground.copy()
        d = np.exp(-((self.yy-cy+30)/34)**2)*np.clip((70-np.maximum(168-self.xx, self.xx-602))/70, 0, 1)
        im *= (1-.13*d)[..., None]
        M = np.float32([[1, 0, 168], [0, 1, cy-70]])
        g = cv2.warpAffine(self.gantry, M, (W, H)); a = cv2.warpAffine(self.ga, M, (W, H))[..., None]
        im = im*(1-a)+g*a
        p0, p3 = np.array([cx-4, cy-18]), np.array([556., -8.])
        p1, p2 = p0+np.array([60, -20]), np.array([590., 80.])
        s = np.linspace(0, 1, 40)[:, None]
        path = (1-s)**3*p0+3*s*(1-s)**2*p1+3*s*s*(1-s)*p2+s**3*p3
        cv2.polylines(im, [np.int32(path*8)], False, (30, 30, 33), 19, cv2.LINE_AA, 3)
        cv2.polylines(im, [np.int32((path-[2, 2])*8)], False, (66, 66, 70), 4, cv2.LINE_AA, 3)
        M = np.float32([[1, 0, cx-32], [0, 1, cy-34]])
        h = cv2.warpAffine(self.head, M, (W, H)); a = cv2.warpAffine(self.hm, M, (W, H))[..., None]
        return im*(1-a)+h*a


class Spray:
    """Chips thrown from the cutter in straight lines, landing with distance, no dust extraction."""
    def __init__(self, rng, mm, color, rate, big=1.):
        self.r, self.mm, self.c, self.rate, self.big = rng, mm, np.array(color, np.float32), rate, big
        self.p = np.zeros((0, 9))

    def step(self, im, ground, src):
        r, n = self.r, self.r.poisson(self.rate/FPS)
        if n:
            a = r.uniform(0, 2*np.pi, n); v = r.uniform(1500, 7000, n)/self.mm/FPS; reach = r.exponential(230, n)/self.mm+15
            z = np.minimum(14, r.lognormal(np.log(2.6*self.big), .55, n)); curl = r.random(n) < .2
            self.p = np.vstack([self.p, np.c_[np.full(n, src[0]), np.full(n, src[1]), v*np.cos(a), v*np.sin(a), reach, np.where(curl, z*4, z), np.where(curl, np.maximum(1.2, z*.35), z*r.uniform(.4, 1, n)), r.uniform(.6, 1.25, n), r.uniform(0, 180, n)]])
        keep = []
        for q in self.p:
            q[0] += q[2]; q[1] += q[3]; v = np.hypot(q[2], q[3]); q[4] -= v
            down = q[4] <= 0
            col = tuple(float(c) for c in np.clip(self.c*q[7], 0, 255))
            blur = 0 if down else v*.18
            ang = q[8] if down else np.degrees(np.arctan2(q[3], q[2]))
            for target in ([im, ground] if down else [im]):
                cv2.ellipse(target, (int(q[0]*16), int(q[1]*16)), (max(8, int((q[5]/self.mm+blur)*8)), max(8, int(q[6]/self.mm*8))), ang, 0, 360, col, -1, cv2.LINE_AA, 4)
            if not down and -20 < q[0] < W+20 and -20 < q[1] < H+20:
                keep.append(q)
        self.p = np.array(keep).reshape(-1, 9)


def arm(tip, ang, tone, sleeve, pose, mmpp, scale=1.):
    """Alpha mask and colour layer of an arm whose fingertip is at tip and which extends back along ang."""
    S = 8
    def P(a, b):      # a mm back from the tip, b mm sideways
        a, b = a/mmpp*scale, b/mmpp*scale
        return (int((tip[0]+a*np.cos(ang)-b*np.sin(ang))*S), int((tip[1]+a*np.sin(ang)+b*np.cos(ang))*S))
    skin, cloth = np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)
    def limb(m, a, b, wide):
        p, q = P(*a), P(*b)
        d = np.hypot(q[0]-p[0], q[1]-p[1])
        nx, ny = -(q[1]-p[1])/d, (q[0]-p[0])/d
        r = wide/2/mmpp*scale*S
        cv2.fillPoly(m, [np.array([[p[0]+nx*r, p[1]+ny*r], [q[0]+nx*r, q[1]+ny*r], [q[0]-nx*r, q[1]-ny*r], [p[0]-nx*r, p[1]-ny*r]], np.int32)], 255, cv2.LINE_AA, 3)
        for c in (p, q):
            cv2.circle(m, c, int(r), 255, -1, cv2.LINE_AA, 3)
    if pose == 'finger':
        limb(skin, (8, 0), (90, 0), 16); limb(skin, (95, -14), (95, 22), 50)
    elif pose == 'open':
        for off, start in [(-33, 22), (-11, 8), (11, 11), (33, 30)]:
            limb(skin, (start, off*1.15), (92, off*.85), 17)
    else:
        limb(skin, (34, -20), (34, 20), 66)
    limb(skin, (115, -16), (115, 18), 62); limb(skin, (120, 0), (230, 0), 58); limb(cloth, (225, 0), (900, 0), 92)
    a = np.maximum(skin, cloth).astype(np.float32)/255
    col = np.where((cloth > skin)[..., None], np.array(sleeve, np.float32), np.array(tone, np.float32))
    round_ = cv2.GaussianBlur(a, (0, 0), 5)
    return a, col*(.62+.42*round_)[..., None]


class Scene:
    def __init__(self, kind='render', seed=0, zone=ZONE, noise=2.5, flicker=.03, vibration=.25):
        self.rng = np.random.default_rng(seed)
        self.zone, self.mm = zone, zone['mm_per_px']
        self.base = table(kind)
        self.noise, self.flicker, self.vib = noise, flicker, vibration
        self.pool = [cv2.resize(self.rng.normal(0, 1, (H, W, 3)).astype(np.float32), (W, H)) for _ in range(6)]
        self.t = 0

    def shot(self, im):
        self.t += 1
        if self.vib:
            dx, dy = self.vib*np.sin(self.t*1.9), self.vib*np.cos(self.t*2.7)
            im = cv2.warpAffine(im, np.float32([[1, 0, dx], [0, 1, dy]]), (W, H), borderMode=cv2.BORDER_REPLICATE)
        g = 1+self.flicker*np.sin(self.t*.31)
        n = np.roll(self.pool[self.t % 6], tuple(self.rng.integers(0, 400, 2)), (0, 1))
        return to_yuv(np.clip(im*g+self.noise*n, 0, 255))

    def learn(self, n=24):
        s = np.stack([self.shot(self.base) for _ in range(n)])
        ref = np.median(s, 0).astype(np.uint8)
        return ref, noise_map(s, ref)

    def detector(self, **over):
        self.depth = depth_map(self.zone)
        return Detector(*self.learn(), self.depth, self.mm, **over)


def put_arm(im, tip, ang, tone, sleeve, pose, mm, shade=.18, move=0.):
    a = 0; c = 0
    for f in ((-.33, 0, .33) if move*3 > 1 else (0,)):       # motion blur over the exposure
        p = (tip[0]+f*move*np.cos(ang), tip[1]+f*move*np.sin(ang))
        q, col = arm(p, ang, tone, sleeve, pose, mm)
        a = a+q[..., None]; c = c+col*q[..., None]
    k = 3 if move*3 > 1 else 1
    a, c = a/k, c/k
    s = cv2.GaussianBlur(np.roll(a[..., 0], (6, 7), (0, 1)), (0, 0), 6)[..., None]
    return im*(1-shade*s)*(1-a)+c


class Chips:
    """Flying chips with motion blur, plus chips that settle. rate = chips landing in the picture per second."""
    def __init__(self, rng, mm, color, rate, big=1.):
        self.rng, self.mm, self.c, self.rate, self.big = rng, mm, np.array(color, np.float32), rate, big

    def one(self, im, blur_mm):
        r = self.rng
        x, y = r.uniform(110, 660), r.uniform(20, 410)
        size = min(14, r.lognormal(np.log(2.6*self.big), .55))
        ln, wd = (size, size*r.uniform(.4, 1)) if r.random() < .8 else (size*4, max(1.2, size*.35))
        t = r.uniform(0, np.pi)
        ln += blur_mm
        cv2.ellipse(im, (int(x*16), int(y*16)), (max(8, int(ln/2/self.mm*16)), max(8, int(wd/2/self.mm*16))), np.degrees(t), 0, 360,
                    tuple(float(v) for v in np.clip(self.c*r.uniform(.6, 1.25), 0, 255)), -1, cv2.LINE_AA, 4)

    def settle(self, ground):
        for _ in range(self.rng.poisson(self.rate/FPS)):
            self.one(ground, 0)

    def fly(self, im):
        for _ in range(self.rng.poisson(max(2, self.rate/4))):
            self.one(im, self.rng.uniform(3, 14))


def entries(kinds, n, chips=True, seed=1, speed=(.25, 2.), **over):
    """Every trial is one arm from a random side. Returns rows with delay after the fingertip crosses the outer line + reach depth."""
    rows = []
    for kind in kinds:
        sc = Scene(kind, seed)
        d = sc.detector(**over)
        ref = sc.learn(12)[0]
        r = sc.rng
        (x0, y0), _, (x1, y1), _ = sc.zone['line']
        for i in range(n):
            if d.rearm(ref):
                raise RuntimeError('rearm refused')
            side = i % 4
            u = r.uniform(.12, .88)
            if side == 3 and .53 < u < .97: u = .35       # the marked blind area
            p = [(x0, y0+u*(y1-y0)), (x1, y0+u*(y1-y0)), (x0+u*(x1-x0), y1), (x0+u*(x1-x0), y0)][side]
            ang = [np.pi, 0, np.pi/2, -np.pi/2][side]+r.uniform(-.5, .5)
            name = list(TONES)[r.integers(len(TONES))]
            pose = ['finger', 'open', 'fist'][r.integers(3)]
            v = np.exp(r.uniform(np.log(speed[0]), np.log(speed[1])))
            step = v*1000/FPS/sc.mm
            normal = np.cos(ang-[np.pi, 0, np.pi/2, -np.pi/2][side])
            pos = -r.uniform(1, 2)*step-6                     # px past the outer line, along the normal
            sleeve = SLEEVES[r.integers(len(SLEEVES))]
            ch = Chips(r, sc.mm, [(214, 182, 140), (205, 208, 212)][i % 2], 60) if chips else None
            hit = None
            limit = 150/sc.mm
            while pos < limit:
                tip = (p[0]-np.cos(ang)*pos/normal, p[1]-np.sin(ang)*pos/normal)
                im = put_arm(sc.base, tip, ang, TONES[name], sleeve, pose, sc.mm, move=v*1.5/sc.mm)
                if ch: ch.fly(im)
                code = d.scan(sc.shot(im))
                if code:
                    hit = pos*sc.mm
                    break
                pos += step*normal
            rows.append(dict(surface=kind, tone=name, pose=pose, speed=v, hit_mm=hit, code=code))
    return rows


def nuisance(kind, seconds, rate, color, big=1., what='chips', seed=3, **over):
    """No person in the scene. Returns the time of the first stop, or None."""
    sc = Scene(kind, seed)
    d = sc.detector(**over)
    ground = sc.base.copy()
    ch = Chips(sc.rng, sc.mm, color, rate, big)
    yy, xx = np.mgrid[0:H, 0:W]
    for i in range(int(seconds*FPS)):
        ch.settle(ground)
        im = ground.copy()
        ch.fly(im)
        if what == 'shadow':        # somebody walks past: soft 25 % shadow slides over the front border
            im *= (1-.25*np.exp(-((xx-(i*3 % 900-60))/70.)**2-((yy-430)/70.)**2))[..., None]
        if what == 'dust':
            im = im*(1-.12*i/(seconds*FPS))+np.array(color, np.float32)*.12*i/(seconds*FPS)
        code = d.scan(sc.shot(im))
        if code:
            return dict(t=round(i/FPS, 2), code=code, x=d.r.x, y=d.r.y, area=round(d.r.area), depth=d.r.depth)
    return None


WOOD, METAL = (214, 182, 140), (205, 208, 212)


class Running:
    """The machine cutting: feed it an optional arm each frame, get the camera buffer back."""
    def __init__(self, seed=0, color=WOOD, rate=150, big=1., vibration=.45, tape=False, **over):
        self.sc = Scene('render', seed, vibration=vibration, flicker=.04)
        self.mach = Machine(self.sc.base)
        if tape:                                              # one plain strip of matte blue tape under the watched border, no pattern
            b = depth_map(self.sc.zone) > 0
            self.mach.bed[b] = table('blue tape')[b]
        self.sc.base = self.mach.image(0, self.mach.bed)
        self.d = self.sc.detector(**over)
        self.ground, self.t = self.mach.bed.copy(), 0.
        self.spray = Spray(self.sc.rng, self.sc.mm, color, rate, big)

    def frame(self, armspec=None, moving=True):
        if moving: self.t += 1/FPS
        im = self.mach.image(self.t, self.ground)
        if moving or len(self.spray.p):
            rate, self.spray.rate = self.spray.rate, self.spray.rate if moving else 0
            self.spray.step(im, self.ground, self.mach.where(self.t)); self.spray.rate = rate
        if armspec: im = put_arm(im, **armspec)
        self.rgb = im
        return self.sc.shot(im)


def running_soak(seconds, **kw):
    s = Running(**kw)
    for i in range(int(seconds*FPS)):
        c = s.d.scan(s.frame())
        if c: return dict(t=round(i/FPS, 2), code=c, x=s.d.r.x, y=s.d.r.y, area=round(s.d.r.area), depth=s.d.r.depth)
    return None


def running_count(seconds, **kw):
    """Long cut with nobody there. After each false stop the border is brushed clean and the cut goes on. Returns stop times."""
    s, stops = Running(**kw), []
    for i in range(int(seconds*FPS)):
        if s.d.scan(s.frame()):
            stops.append(dict(t=round(i/FPS, 1), code=s.d.r.code, x=s.d.r.x, y=s.d.r.y, area=round(s.d.r.area)))
            s.ground = s.mach.bed.copy(); s.spray.p = s.spray.p[:0]
            s.d.rearm(np.median([s.frame() for _ in range(12)], 0).astype(np.uint8))
    return stops


def running_entries(n, seed=11, speed=(.25, 2.), **kw):
    """A hand reaches in while the machine cuts. The cut continues between reaches; the border is re-learned after each stop."""
    rows, s = [], Running(seed=seed, **kw)
    r = s.sc.rng
    (x0, y0), _, (x1, y1), _ = s.sc.zone['line']
    for i in range(n):
        if i % 8 == 0: s.ground = s.mach.bed.copy()                 # operator brushes the border clean
        s.spray.p = s.spray.p[:0]
        code = s.d.rearm(np.median([s.frame() for _ in range(12)], 0).astype(np.uint8))
        if code:
            s.ground = s.mach.bed.copy(); s.d.rearm(np.median([s.frame() for _ in range(12)], 0).astype(np.uint8))
        early = next((s.d.r.code for _ in range(int(r.integers(10, 60))) if s.d.scan(s.frame())), 0)
        side = i % 4; u = r.uniform(.12, .88)
        if side == 3 and u > .53: u = .35
        p = [(x0, y0+u*(y1-y0)), (x1, y0+u*(y1-y0)), (x0+u*(x1-x0), y1), (x0+u*(x1-x0), y0)][side]
        n0 = [np.pi, 0, np.pi/2, -np.pi/2][side]; ang = n0+r.uniform(-.5, .5)
        name, pose = list(TONES)[r.integers(len(TONES))], ['finger', 'open', 'fist'][r.integers(3)]
        v = np.exp(r.uniform(np.log(speed[0]), np.log(speed[1]))); step = v*1000/FPS/s.sc.mm
        pos, hit, c = -r.uniform(1, 2)*step-6, None, 0
        while pos*s.sc.mm < 150 and not early:
            tip = (p[0]-np.cos(ang)*pos/np.cos(ang-n0), p[1]-np.sin(ang)*pos/np.cos(ang-n0))
            c = s.d.scan(s.frame(dict(tip=tip, ang=ang, tone=TONES[name], sleeve=SLEEVES[r.integers(1, 2)], pose=pose, mm=s.sc.mm, move=v*1.5/s.sc.mm)))
            if c: hit = pos*s.sc.mm; break
            pos += step*np.cos(ang-n0)
        rows.append(dict(surface='CNC running', tone=name, pose=pose, speed=v, hit_mm=hit, code=c, false_stop_before=early))
    return rows


def summary(rows):
    out = {}
    for key in ['surface', 'tone', 'pose']:
        for v in dict.fromkeys(r[key] for r in rows):
            g = [r for r in rows if r[key] == v]
            h = [r['hit_mm'] for r in g if r['hit_mm'] is not None]
            out[v] = dict(n=len(g), stopped=len(h), fingertip_mm_p50=round(float(np.median(h)), 1) if h else None, p95=round(float(np.percentile(h, 95)), 1) if h else None)
    return out


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('--n', type=int, default=40); a.add_argument('--seconds', type=int, default=20)
    a.add_argument('--only', choices=['still', 'running'])
    a = a.parse_args()
    show = lambda rows: [print(f"  {k:22s} stopped {v['stopped']:3d}/{v['n']:<3d}  fingertip past line, mm: median {v['fingertip_mm_p50']}  p95 {v['p95']}") for k, v in summary(rows).items()]
    if a.only != 'running':
        print('MACHINE STILL, hand entries'); rows = entries(['render', 'mdf', 'plywood', 'black rubber', 'blue tape', 'aluminium'], a.n); show(rows)
        for r in rows:
            if r['hit_mm'] is None: print('  MISSED', r['surface'], '|', r['tone'], '|', r['pose'], '|', round(r['speed'], 2), 'm/s')
        for name, kw in {'wood chips 60/s': dict(rate=60, color=WOOD), 'metal chips 60/s': dict(rate=60, color=METAL), 'passing shadow 25%': dict(rate=20, color=WOOD, what='shadow'), 'fine dust film': dict(rate=20, color=WOOD, what='dust')}.items():
            print(f'  {name:24s}', nuisance('render', a.seconds, **kw) or f'no stop in {a.seconds} s')
    if a.only != 'still':
        print('CNC RUNNING, hand entries'); rows = running_entries(a.n*2); show(rows)
        print('  false stops while waiting for the hand:', sum(bool(r['false_stop_before']) for r in rows), 'of', len(rows))
        for r in rows:
            if r['hit_mm'] is None and not r['false_stop_before']: print('  MISSED', r['tone'], '|', r['pose'], '|', round(r['speed'], 2), 'm/s')
        print('CNC RUNNING, nobody there')
        for name, kw in {'wood 150/s': dict(color=WOOD, rate=150), 'wood 400/s': dict(color=WOOD, rate=400), 'metal 150/s': dict(color=METAL, rate=150), 'big metal curls 100/s': dict(color=METAL, rate=100, big=1.7)}.items():
            for seed in (1, 2): print(f'  {name:24s} seed {seed}', running_soak(a.seconds, seed=seed, **kw) or f'no stop in {a.seconds} s')
