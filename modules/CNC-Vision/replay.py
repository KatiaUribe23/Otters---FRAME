"""Replay the exact synthetic overhead frames used to make the workshop video."""
import json
from pathlib import Path
import numpy as np
from detector import Detector, HERE, validate


def run():
    folder=HERE/'workshop-replay'
    meta=json.loads((folder/'scene.json').read_text())
    with np.load(folder/'scene.npz',allow_pickle=False) as f:
        ref=f['ref']
        trace=f['trace']
    mask=validate(ref,meta['polygons'])
    detector=Detector(ref,mask)
    total=0
    for i,name in enumerate(meta['names']):
        with np.load(folder/f'case{i+1}.npz',allow_pickle=False) as f:
            frames=np.add(f['delta'],ref,dtype=np.uint8)
        observed=np.array([detector.scan(a) for a in frames])
        np.testing.assert_array_equal(observed,trace[i],err_msg=name)
        ix=np.flatnonzero(observed>=0)
        print(f"{name:36s}  " + (f"first hit at frame {ix[0]}" if len(ix) else "no hit"))
        total+=len(frames)
    print(f'{total} detector outputs matched on synthetic frames. No camera or machine tested.')


if __name__=='__main__':
    run()
