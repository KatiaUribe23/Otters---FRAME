"""Pi bench checks only. No machine output or safety conclusion."""
import argparse
import json
import multiprocessing as mp
from pathlib import Path
import sys
import threading
import time
import queue
from collections import deque
import numpy as np
from PIL import Image, ImageDraw
from detector import Detector, W,H, region, load, fingerprint
from monitor import camera, stamp_problem, now, stats, LIMIT_NS


class Trial:
    """Decide a single prompted bench trial. There is no automatic arming of machinery."""
    def __init__(self,ref,mask,polys,which):
        self.whole=Detector(ref,mask)
        self.target=None if not which else Detector(ref,region(polys[which-1]))
        self.which=which
        self.status='pending'
        self.peak=0
        self.first=None
        self.n=0

    def frame(self,f,ready):
        if self.status!='pending':
            return self.status
        self.n+=1
        hit=self.whole.scan(f)
        if hit>=0:
            self.first=[hit%W,hit//W]
            if not self.which:
                self.status='nuisance change during empty trial'
            elif not ready:
                self.status='change before cue'
            elif self.target.scan(f)<0:
                self.status='first change outside requested strip'
            else:
                self.status='target strip responded'
        return self.status

    def finish(self):
        if self.status=='pending':
            self.status='no response during target trial' if self.which else 'empty trial completed'
        return self.status


def labels(folder,polys,ref):
    im=Image.fromarray(ref).convert('RGB').resize((W*2,H*2))
    g=ImageDraw.Draw(im,'RGBA')
    report=[]
    for i,poly in enumerate(polys,1):
        sel=region(poly)
        d=Detector(ref,sel)
        y,x=np.where(sel)
        j=np.argmin((x-x.mean())**2+(y-y.mean())**2)
        u,v=int(2*x[j]),int(2*y[j])
        g.polygon([(a*2,b*2) for a,b in poly],outline=(45,254,201),fill=(35,220,205,80),width=3)
        g.ellipse((u-15,v-15,u+15,v+15),fill=(12,25,42))
        g.text((u,v),str(i),anchor='mm',fill='white')
        report.append({'strip':i,'pixels':int(sel.sum()),'paired_fraction':round(d.pair_fraction,4)})
    im.save(folder/'strip-map.png')
    return report


def worker(folder,which,duration,out):
    cam=None
    try:
        from picamera2 import MappedArray
        ref,mask,setup=load(folder)
        polys=json.loads((folder/'zones.json').read_text())['polygons']
        probe=Trial(ref,mask,polys,which)
        cam=camera(setup)
        done=threading.Event()
        samples=deque(maxlen=36000)
        last=None
        n=0
        first=None
        signaled=False
        fail=[]
        meta={}
        def on_frame(req):
            nonlocal first,last,n,signaled,meta
            if done.is_set():
                return
            try:
                n+=1
                if n<=setup['fps']:
                    return
                md=req.get_metadata()
                stamp=md.get('SensorTimestamp')
                error=stamp_problem(stamp,last,now(),setup['fps'])
                if error:
                    raise RuntimeError(error)
                if first is None:
                    first=stamp
                    meta={k:float(md[k]) for k in ['ExposureTime','AnalogueGain','LensPosition','FrameDuration'] if k in md}
                last=stamp
                elapsed=(stamp-first)*1e-9
                start_delay=2.0 if which else 0.0
                if which and not signaled and elapsed>=start_delay:
                    print(f'NOW  |  move an inert test paddle across strip {which} on the mock table',flush=True)
                    signaled=True
                with MappedArray(req,'main') as mapped:
                    start=now()
                    status=probe.frame(mapped.array[:H,:W],signaled)
                    end=now()
                samples.append((stamp,now(),end-start,end))
                if now()-stamp>LIMIT_NS:
                    raise RuntimeError('late callback')
                if status!='pending' or elapsed>=duration+start_delay:
                    done.set()
            except Exception as ex:
                fail.append(repr(ex))
                done.set()
        cam.pre_callback=on_frame
        cam.start(show_preview=False)
        if not done.wait(duration+8):
            raise TimeoutError('camera stalled')
        if fail:
            raise RuntimeError(fail[0])
        data=stats(samples)
        if len(samples)<2 or data['received_fps']<.95*setup['fps']:
            outcome='insufficient frame rate or sample count'
        else:
            outcome=probe.finish()
        out.put(dict(result=outcome,timing=data,first_tile=probe.first,capture=meta,
                     camera=setup,source='local camera',strip=which))
    except BaseException as ex:
        out.put({'result':'test fault','detail':repr(ex),'strip':which})
    finally:
        if cam is not None:
            cam.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--strip',type=int,default=0,help='1-based strip on strip-map.png. Default 0 means empty scene.')
    p.add_argument('--seconds',type=int,default=15,choices=range(3,241),metavar='3..240')
    p.add_argument('--map-only',action='store_true')
    a=p.parse_args()
    ref,mask,setup=load(a.folder)
    polys=json.loads((a.folder/'zones.json').read_text())['polygons']
    report=labels(a.folder,polys,ref)
    print('BENCH ONLY | independent of monitor | no machine output',flush=True)
    print(json.dumps(report,indent=2),flush=True)
    if a.map_only:
        return 0
    if not 0<=a.strip<=len(polys):
        p.error('strip outside marked range')
    print('Use an empty mock-up and wait for NOW.' if a.strip else 'Keep the mock-up empty throughout.',flush=True)
    ctx=mp.get_context('spawn')
    answers=ctx.Queue()
    child=ctx.Process(target=worker,args=(a.folder,a.strip,a.seconds,answers))
    child.start()
    try:
        try:
            record=answers.get(timeout=a.seconds+26)
        except queue.Empty:
            record={'result':'test fault','detail':'No worker response','strip':a.strip}
    finally:
        child.join(2)
        if child.is_alive():
            child.terminate()
            child.join(1)
        if child.is_alive():
            child.kill()
            child.join()
    record.update(safety_validation=False,reference=fingerprint(ref,setup),polygons=polys,
                  time=time.time(),requested_seconds=a.seconds)
    name=a.folder/f'trial-{time.time_ns()}.json'
    name.write_text(json.dumps(record,indent=2))
    print(json.dumps(record,indent=2),name)
    return 0 if record['result'] in ('target strip responded','empty trial completed') else 2


if __name__=='__main__':
    sys.exit(main())
