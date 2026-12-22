"""Python side of the detector: zone geometry, defaults, ctypes wrapper."""
import ctypes as ct
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
W, H = 768, 432
CODES = {0: 'clear', 1: 'hand or object entering', 2: 'large object in the border', 3: 'border no longer matches setup (chip pile, moved item or camera)',
         4: 'lighting changed or lens covered', 5: 'camera picture frozen'}
DEFAULTS = dict(ty=16, tc=8, shadow_pct=26, bright_pct=14, finger_mm=14.0, edge_mm=12.0, reach_mm=25.0, min_mm2=130.0, strong_mm2=350.0, area_mm2=700.0, confirm=2, tick=60, frozen=2)


class Params(ct.Structure):
    _fields_ = [('w', ct.c_int), ('h', ct.c_int), ('mmpp', ct.c_float), ('ty', ct.c_int), ('tc', ct.c_int), ('shadow_pct', ct.c_int), ('bright_pct', ct.c_int),
                ('finger_mm', ct.c_float), ('edge_mm', ct.c_float), ('reach_mm', ct.c_float), ('min_mm2', ct.c_float), ('strong_mm2', ct.c_float), ('area_mm2', ct.c_float),
                ('confirm', ct.c_int), ('tick', ct.c_int), ('frozen', ct.c_int)]


class Result(ct.Structure):
    _fields_ = [('code', ct.c_int), ('x', ct.c_int), ('y', ct.c_int), ('area', ct.c_float), ('depth', ct.c_float), ('gain', ct.c_float), ('changed', ct.c_int)]


def _polygon(points):
    if not isinstance(points, list) or not 3 <= len(points) <= 100:
        raise ValueError('An outline needs 3 to 100 corners')
    for q in points:
        if len(q) != 2 or not (0 <= q[0] < W and 0 <= q[1] < H):
            raise ValueError('A corner is outside the picture')
    im = Image.new('L', (W, H))
    ImageDraw.Draw(im).polygon([tuple(q) for q in points], fill=1)
    return np.asarray(im) > 0


def depth_map(zone):
    """Millimetres inside the outer line (1..ring), 0 where not watched."""
    line, mmpp, ring = zone['line'], float(zone['mm_per_px']), float(zone['ring_mm'])
    if not .5 <= mmpp <= 4.0:
        raise ValueError(f'{mmpp:.2f} mm per pixel. Above 4 a finger is too small to see: lower the camera or use a longer lens')
    if not 50 <= ring <= 250:
        raise ValueError('Border width must be 50 to 250 mm')
    if any(not (4 <= x < W-4 and 4 <= y < H-4) for x, y in line):
        raise ValueError('The outer line must stay 4 pixels inside the picture')
    inside = _polygon(line)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    best = np.full((H, W), 1e9, np.float32)
    for (x0, y0), (x1, y1) in zip(line, line[1:]+line[:1]):
        dx, dy = x1-x0, y1-y0
        t = np.clip(((xx-x0)*dx+(yy-y0)*dy)/max(1e-6, dx*dx+dy*dy), 0, 1)
        best = np.minimum(best, np.hypot(xx-x0-t*dx, yy-y0-t*dy))
    mm = best*mmpp
    depth = np.where(inside & (mm < ring), np.clip(mm, 1, 250), 0).astype(np.uint8)
    for hole in zone.get('blind', []):
        depth[_polygon(hole)] = 0
    if np.count_nonzero(depth) < 2000:
        raise ValueError('The watched border is too small')
    return depth


def fingerprint(ref, setup):
    return hashlib.sha256(ref.tobytes()+json.dumps(setup, sort_keys=True).encode()).hexdigest()[:16]


class Detector:
    def __init__(self, ref, noise, depth, mmpp, **over):
        so = HERE/'libhandstop.so'
        if not so.exists():
            raise RuntimeError('Run "make" first')
        self.lib = L = ct.CDLL(str(so))
        L.hs_create.restype = ct.c_void_p
        L.hs_create.argtypes = [ct.c_void_p]*4
        L.hs_free.argtypes = [ct.c_void_p]
        L.hs_scan.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_int, ct.c_void_p]
        L.hs_rearm.argtypes = [ct.c_void_p]*3
        L.hs_mask.argtypes = [ct.c_void_p]*3
        self.ctx = None
        if ref.shape != (H*3//2, W) or ref.dtype != np.uint8 or noise.shape != (H, W) or depth.shape != (H, W):
            raise ValueError('Bad reference shape')
        self.params = Params(w=W, h=H, mmpp=mmpp, **{**DEFAULTS, **over})
        ref, noise, depth = (np.ascontiguousarray(a, np.uint8) for a in (ref, noise, depth))
        self.ctx = L.hs_create(ct.byref(self.params), ref.ctypes.data, noise.ctypes.data, depth.ctypes.data)
        if not self.ctx:
            raise RuntimeError('Detector setup failed')
        self.r = Result()
        self._ref = ct.byref(self.r)

    def __del__(self):
        if getattr(self, 'ctx', None):
            self.lib.hs_free(self.ctx)

    def scan(self, yuv):
        """yuv: Picamera2 YUV420 buffer, (H*3/2, stride) uint8, stride may include padding."""
        if yuv.dtype != np.uint8 or yuv.ndim != 2 or yuv.shape[0] != H*3//2 or yuv.strides[1] != 1 or yuv.strides[0] < W or yuv.strides[0] % 2:
            raise ValueError('Unexpected camera buffer')
        code = self.lib.hs_scan(self.ctx, yuv.ctypes.data, yuv.strides[0], self._ref)
        if code < 0:
            raise RuntimeError('Scan failed')
        return code

    def rearm(self, mean):
        mean = np.ascontiguousarray(mean, np.uint8)
        if mean.shape != (H*3//2, W):
            raise ValueError('Bad picture')
        return self.lib.hs_rearm(self.ctx, mean.ctypes.data, self._ref)

    def masks(self):
        a, b = np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)
        self.lib.hs_mask(self.ctx, a.ctypes.data, b.ctypes.data)
        return a, b


def noise_map(pics, ref):
    """Three standard deviations of true pixel noise. Lamp flicker changes the whole picture and is divided out first."""
    y, r = pics[:, :H].astype(np.float32), ref[:H].astype(np.float32)
    ok = r > 40
    if np.count_nonzero(ok) > 1000:
        y /= np.array([np.median(p[ok]/r[ok]) for p in y], np.float32)[:, None, None]
    sd = np.clip(np.ceil(3*y.std(0)), 0, 80).astype(np.uint8)
    return np.asarray(Image.fromarray(sd).resize((W//8, H//8), Image.BOX).resize((W, H), Image.BILINEAR))


def unpad(yuv):
    """Copy a possibly padded YUV420 buffer to a tight (H*3/2, W) one."""
    s = yuv.shape[1]
    if s == W:
        return yuv.copy()
    out = np.empty((H*3//2, W), np.uint8)
    out[:H] = yuv[:H, :W]
    out[H:] = np.ascontiguousarray(yuv[H:]).reshape(H, s//2)[:, :W//2].reshape(H//2, W)
    return out


def to_rgb(yuv):
    y = yuv[:H].astype(np.float32)
    c = yuv[H:].reshape(H, W//2).astype(np.float32)-128
    u, v = (np.repeat(np.repeat(a, 2, 0), 2, 1) for a in (c[:H//2], c[H//2:]))
    return np.clip(np.stack([y+1.402*v, y-.344*u-.714*v, y+1.772*u], -1), 0, 255).astype(np.uint8)


def to_yuv(rgb):
    r, g, b = (rgb[..., i].astype(np.float32) for i in range(3))
    y = .299*r+.587*g+.114*b
    half = lambda a: a.reshape(H//2, 2, W//2, 2).mean((1, 3))
    out = np.empty((H*3//2, W), np.uint8)
    out[:H] = np.clip(y+.5, 0, 255)
    c = np.concatenate([half((b-y)*.564), half((r-y)*.713)])+128.5
    out[H:] = np.clip(c, 0, 255).astype(np.uint8).reshape(H//2, W)
    return out
