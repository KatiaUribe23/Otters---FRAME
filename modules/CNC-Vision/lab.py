"""Create deterministic synthetic inputs and measure the native scan call only."""
import sys
import json
import platform
from time import perf_counter_ns
import numpy as np
from detector import W,H,SIZE,HERE,Detector,validate

def box(x,y,w,h):
    return [[x,y],[x+w-1,y],[x+w-1,y+h-1],[x,y+h-1]]


POLYS=[box(152,34,464,32),box(152,366,464,32),box(152,66,32,300),box(584,66,32,300)]


def scene():
    y,x=np.indices(SIZE)
    ref=np.full(SIZE,90,np.uint8)
    ref[66:366,184:584]=130
    stripe=((x//8+y//8)%2*156+42).astype(np.uint8)
    mask=validate(stripe,POLYS)
    ref[mask>0]=stripe[mask>0]
    return ref,mask


def replay(pattern=True):
    ref,mask=scene()
    d=Detector(ref,mask,pattern)
    data={}
    for case in ['cross','hidden','shadow','gantry']:
        samples=[]
        for n in range(81):
            tip=88+3*min(n,80-n)
            f=ref.copy()
            f[95:327,300+n:324+n]=47
            if case=='cross':
                f[182:212,:tip]=115
            if case=='shadow':
                f[182:212,:tip]//=2
            k=d.scan(f)
            samples.append(None if k<0 else [k%W,k//W])
        data[case]=samples
    return data


def demo():
    s=(HERE/'demo.template').read_text().replace('@@FRAMES@@',json.dumps(replay()))
    (HERE/'CNC-Watch-Demo.html').write_text(s)
    print('Open CNC-Watch-Demo.html in a browser')


def bench():
    ref,mask=scene()
    rng=np.random.default_rng(721)
    n=12000
    frames=[(ref+rng.integers(-6,7,SIZE,dtype=np.int16)).astype(np.uint8) for _ in range(96)]
    result=dict(platform=platform.machine(),cpu=platform.processor(),python=platform.python_version(),
                dimensions=[W,H],samples_per_case=n,units='microseconds',method='ctypes scan on precomputed synthetic frames, no acquisition, IPC or machine')
    if platform.system()=='Linux':
        result['cpu']=next((s.split(':')[-1].strip() for s in open('/proc/cpuinfo').read().splitlines()
                          if 'model name' in s),'unknown')
    for key,m in [('four_strips',mask),('full_image',np.ones_like(mask))]:
        detector=Detector(ref,m)
        times=[]
        for i in range(n+500):
            f=frames[i%len(frames)]
            start=perf_counter_ns()
            idx=detector.scan(f)
            elapsed=perf_counter_ns()-start
            if idx!=-1:
                raise RuntimeError('unexpected change')
            if i>=500:
                times.append(elapsed/1000)
        result[key]={'pixels':int(m.sum()),**dict(zip(['p50','p95','p99','max'],
            np.round(np.percentile(times,[50,95,99,100]),3).tolist()))}
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    {'demo':demo,'bench':bench}[sys.argv[1]]()
