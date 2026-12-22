"""Synthetic matched tests. Sampling model only. No hardware or real-world reliability claim."""
import json
import numpy as np
from detector import Detector
from lab import scene


def compare(n=200):
    ref,mask=scene()
    rng=np.random.default_rng(921)
    ds=[Detector(ref,mask,pattern=v) for v in (False,True)]
    rows={}
    def cases(key,seq):
        rec=rows.setdefault(key,[])
        first=[None,None]
        for i,fr in enumerate(seq):
            for j,d in enumerate(ds):
                if first[j] is None and d.scan(fr)>=0:
                    first[j]=i
            if None not in first:
                break
        rec.append(first)
    for i in range(n):
        side=i%4
        center=int(rng.integers(100,321))
        x=174+center
        span=int(rng.integers(12,41))
        level=int(rng.integers(5,246))
        step=int(rng.integers(1,9))
        def reach():
            for t in range(0,48,step):
                f=ref.copy()
                if side==0: f[center:center+span,:153+t]=level
                if side==1: f[center:center+span,615-t:]=level
                if side==2: f[:35+t,x:x+span]=level
                if side==3: f[397-t:,x:x+span]=level
                yield f
        cases('visible_crossing',reach())
        f=ref.copy()
        f[center:center+span,:215]=(f[center:center+span,:215]*rng.uniform(.40,.85)).astype(np.uint8)
        cases('moderate_shadow',[f])
        f=ref.copy()
        f[center:center+span,:215]=(f[center:center+span,:215]*rng.uniform(.03,.30)).astype(np.uint8)
        cases('deep_shadow',[f])
        f=ref.copy()
        f[center:center+span,201:533]=level
        cases('inside_only',[f])
        f=ref.copy()
        k=int(rng.integers(1,9))
        f[center:center+k,162:162+k]=level
        cases('small_debris',[f])
    out={}
    for key,row in rows.items():
        out[key]=dict(trials=n,brightness_trips=sum(a is not None for a,b in row),
                      pattern_trips=sum(b is not None for a,b in row))
        if key=='visible_crossing':
            delays=[b-a for a,b in row if a is not None and b is not None]
            out[key].update(matched=len(delays),additional_frames_p50_p95_max=np.percentile(delays,[50,95,100]).tolist())
    return out

if __name__=='__main__':
    print(json.dumps(compare(),indent=2))
