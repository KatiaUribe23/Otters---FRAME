"""Fixed-reference change detection for a bench test. No run-permit state."""
import ctypes as ct
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
W, H = 768, 432
DELTA, COUNT = 28, 12
SIZE = (H, W)


def region(points):
    if not isinstance(points, list) or not 3 <= len(points) <= 100:
        raise ValueError("Use 3 to 100 vertices per strip")
    for p in points:
        if (not isinstance(p, list) or len(p) != 2 or any(type(v) != int for v in p)
                or not (0 <= p[0] < W and 0 <= p[1] < H)):
            raise ValueError("Invalid vertex")
    im = Image.new("L", (W,H))
    ImageDraw.Draw(im).polygon([tuple(p) for p in points], fill=1)
    return np.asarray(im)


def validate(ref, polygons):
    if ref.shape != SIZE or ref.dtype != np.uint8:
        raise ValueError("Invalid reference format")
    if not isinstance(polygons, list) or not 1 <= len(polygons) <= 32:
        raise ValueError("Select one or more strips")
    mask = np.zeros_like(ref)
    for p in polygons:
        m = region(p)
        pixels = ref[m != 0]
        if len(pixels) < 512 or not 32 < pixels.mean() < 222 or pixels.std() < 12:
            raise ValueError("Strip too small, clipped or flat. Check lighting, pattern and focus")
        mask |= m
    return mask


def fingerprint(ref, settings):
    return hashlib.sha256(ref.tobytes()+json.dumps(settings,sort_keys=True).encode()).hexdigest()


def load(folder):
    with np.load(folder/'reference.npz',allow_pickle=False) as f:
        ref, setup = f['ref'], json.loads(f['setup'].item())
    zones=json.loads((folder/'zones.json').read_text())
    if zones['id'] != fingerprint(ref,setup):
        raise ValueError("Wrong reference for zones. Redraw on the current snapshot")
    return ref, validate(ref,zones['polygons']), setup


class Detector:
    def __init__(self,ref,mask,pattern=True):
        if any(a.shape != SIZE or a.dtype != np.uint8 for a in (ref,mask)) or not mask.any():
            raise ValueError("Invalid frame or empty mask")
        ref,mask = map(np.ascontiguousarray,(ref,mask))
        self.lib = lib = ct.CDLL(str(HERE/'libwatch.so'))
        lib.watch_create.argtypes=[ct.c_void_p]*2+[ct.c_int]*5
        lib.watch_create.restype=ct.c_void_p
        lib.watch_free.argtypes=[ct.c_void_p]
        lib.watch_free.restype=None
        lib.watch_paired.argtypes=[ct.c_void_p]
        lib.watch_paired.restype=ct.c_int
        self.fn=lib.watch_scan
        self.fn.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_int]
        self.fn.restype=ct.c_int
        self.ctx=lib.watch_create(ref.ctypes.data,mask.ctypes.data,W,H,DELTA,COUNT,int(pattern))
        if not self.ctx:
            raise RuntimeError("Detector init failed")
        self.pair_fraction=lib.watch_paired(self.ctx)/int(np.count_nonzero(mask))

    def __del__(self):
        if getattr(self,'ctx',None):
            self.lib.watch_free(self.ctx)

    def scan(self, y):
        if y.shape != SIZE or y.dtype != np.uint8 or y.strides[1]!=1 or not W<=y.strides[0]<=65536:
            raise ValueError("Unexpected luma layout")
        index=self.fn(self.ctx,y.ctypes.data,y.strides[0])
        if index < -1:
            raise RuntimeError("Scanner error")
        return index  # -1 means no observed change, never evidence of safety
