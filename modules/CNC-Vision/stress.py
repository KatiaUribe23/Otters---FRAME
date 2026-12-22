"""Synthetic sensitivity of the empty workshop reference to subpixel motion and sensor noise."""
from pathlib import Path
import numpy as np
import json
from detector import validate,Detector,HERE


def stress():
    folder=HERE/'workshop-replay'
    with np.load(folder/'scene.npz',allow_pickle=False) as f:
        ref=f['ref']
    polys=json.loads((folder/'scene.json').read_text())['polygons']
    d=Detector(ref,validate(ref,polys))
    rng=np.random.default_rng(123)
    print('Empty simulated workshop, additive Gaussian noise SD 4, 30 trials per setting')
    for gain,offset in [(1,0),(.92,0),(1.08,0),(1,.15),(1,.33),(1,.5),(1,1)]:
        frame=np.clip(gain*(ref.astype(float)*(1-offset)+np.roll(ref,1,axis=1)*offset),0,255)
        hits=0
        for _ in range(30):
            f=np.clip(frame+rng.normal(0,4,ref.shape),0,255).astype('uint8')
            hits+=int(d.scan(f)>=0)
        print(f'gain {gain:4.2f}   horizontal shift {offset:4.2f} px   nuisance trips {hits:2d}/30')


if __name__=='__main__':
    stress()
