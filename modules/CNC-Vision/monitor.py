"""Bench-only monitor. A child owns the camera. A separate receiver simulates a stop.
No device output, automatic restart, physical interlock or guarantee of detection.
"""
import argparse
import base64
from collections import deque
import io
import json
import multiprocessing
from pathlib import Path
import socket
import sys
import threading
import time
import numpy as np
from PIL import Image
from detector import Detector, W, H, HERE, fingerprint, load

LIMIT_NS=50_000_000  # diagnostics only, not a safety timing guarantee
BOOT_TIMEOUT=20.0


def now():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def stamp_problem(stamp, last, t, fps):
    if type(stamp) is not int or stamp <= 0 or stamp > t:
        return 'invalid sensor time'
    if t-stamp > LIMIT_NS:
        return 'old frame'
    if last is not None:
        if stamp <= last:
            return 'repeated or reversed timestamp'
        if (stamp-last)*fps > 1_600_000_000:
            return 'frame gap'
    return None


def camera(setup):
    from picamera2 import Picamera2
    from libcamera import controls
    cam=Picamera2()
    fps=setup['fps']
    modes=[m for m in cam.sensor_modes if m['fps']>=fps-0.1 and
           m['size'][0]>=W and m['size'][1]>=H]
    if not modes:
        raise RuntimeError(f"No {fps} FPS mode. Run rpicam-hello --list-cameras")
    mode=max(modes,key=lambda m:m['fps'])
    us=round(1e6/fps)
    fixed={'FrameDurationLimits':(us,us),'AeEnable':False,
           'ExposureTime':setup['exposure_us'],'AnalogueGain':setup['gain'],
           'AwbEnable':False,'ColourGains':(1.5,1.5),
           'NoiseReductionMode':controls.draft.NoiseReductionModeEnum.Off}
    if 'AfMode' in cam.camera_controls:
        fixed.update(AfMode=controls.AfModeEnum.Manual,LensPosition=setup['focus'])
    cfg=cam.create_video_configuration(main={'size':(W,H),'format':'YUV420'},
        sensor={'output_size':mode['size'],'bit_depth':mode['bit_depth']},
        buffer_count=4,queue=False,controls=fixed)
    cam.configure(cfg)
    actual=cam.camera_configuration()
    if tuple(actual['main']['size'])!=(W,H) or actual['main']['format']!='YUV420':
        raise RuntimeError('Unexpected camera output')
    info={'model':cam.camera_properties.get('Model','unknown'),
          'size':list(actual['sensor']['output_size']),'bits':actual['sensor']['bit_depth']}
    if 'sensor' in setup and setup['sensor']!=info:
        raise RuntimeError('Sensor mode changed. Recalibrate on bench')
    setup['sensor']=info
    return cam


def write_reference(folder,ref,setup):
    folder.mkdir(exist_ok=False,parents=True)
    np.savez_compressed(folder/'reference.npz',ref=ref,setup=json.dumps(setup))
    out=io.BytesIO()
    Image.fromarray(ref).save(out,format='PNG')
    html=(HERE/'editor.template').read_text().replace('@@REF@@',base64.b64encode(out.getvalue()).decode())
    (folder/'zones.html').write_text(html.replace('@@ID@@',fingerprint(ref,setup)))


def calibrate(a):
    if a.folder.exists():
        raise FileExistsError('Use an unused calibration directory')
    setup=dict(fps=a.fps,exposure_us=a.exposure_us,gain=a.gain,focus=a.focus)
    if not (50<=a.exposure_us<1e6/a.fps and 1<=a.gain<=8 and 0<=a.focus<=10):
        raise ValueError('Invalid exposure, gain or focus')
    cam=camera(setup)
    try:
        cam.start(show_preview=False)
        time.sleep(1)
        samples=[cam.capture_array('main')[:H,:W].copy() for _ in range(21)]
    finally:
        cam.close()
    ref=np.median(samples,axis=0).astype(np.uint8)
    write_reference(a.folder,ref,setup)
    print('Check the picture and mark entry strips in',a.folder/'zones.html')
    print('Copy the exported zones.json to',a.folder)


def send(link,kind,**data):
    link.send(json.dumps(dict(kind=kind,**data),allow_nan=False).encode())


def observe(link,folder):
    """Picamera2 invokes the callback once per processed request. No display or frame backlog."""
    ended=threading.Event()
    cam=None
    try:
        ref,mask,setup=load(folder)
        detector=Detector(ref,mask)
        cam=camera(setup)
        from picamera2 import MappedArray
        last=None
        warmed=0
        def frame(req):
            nonlocal last,warmed
            if ended.is_set():
                return
            try:
                if warmed < setup['fps']:  # allow manual settings to settle, monitor not active
                    warmed+=1
                    return
                stamp=req.get_metadata().get('SensorTimestamp')
                problem=stamp_problem(stamp,last,now(),setup['fps'])
                if problem:
                    send(link,'fault',reason=problem)
                    ended.set()
                    return
                last=stamp
                with MappedArray(req,'main') as mapped:
                    start=now()
                    tile=detector.scan(mapped.array[:H,:W])
                    done=now()
                if tile>=0:
                    send(link,'trip',tile=[tile%W,tile//W],stamp=stamp,done=done,scan=done-start)
                    ended.set()
                else:
                    send(link,'sample',stamp=stamp,done=done,scan=done-start)
            except Exception as e:
                ended.set()
                send(link,'fault',reason=repr(e))
        cam.pre_callback=frame
        cam.start(show_preview=False)
        ended.wait()
    except BaseException as e:
        send(link,'fault',reason=repr(e))
    finally:
        if cam is not None:
            cam.close()
        link.close()


def stats(rows):
    if len(rows)<2:
        return {'frames':len(rows)}
    t=np.array(rows,dtype=np.int64)
    out={'frames':len(rows),'received_fps':round((len(rows)-1)*1e9/int(t[-1,1]-t[0,1]),2)}
    for name,values in [('scan',t[:,2]),('sensor_to_decision',t[:,3]-t[:,0]),
                        ('sensor_to_receiver',t[:,1]-t[:,0]),('frame_interval',np.diff(t[:,0]))]:
        out[name+'_ms']=dict(zip(('p50','p95','p99','max'),np.round(
            np.percentile(values,[50,95,99,100])/1e6,4).tolist()))
    return out


def receive(link,rows,timeout=BOOT_TIMEOUT,announce=True):
    link.settimeout(timeout)
    last=None
    while True:
        try:
            packet=link.recv(4096)
        except socket.timeout:
            return 'no frame heartbeat' if rows else 'camera startup timeout'
        t=now()
        if not packet:
            return 'worker disconnected'
        msg=json.loads(packet)
        if msg['kind']=='fault':
            return msg['reason']
        if msg['kind'] not in ('sample','trip'):
            return 'invalid message'
        stamp=msg['stamp']
        rows.append((stamp,t,msg['scan'],msg['done']))
        if msg['kind']=='trip':
            return f"visual change at tile {msg['tile']} (sensor to receiver {(t-stamp)/1e6:.3f} ms)"
        if not 0<=t-stamp<=LIMIT_NS or (last is not None and t-last>LIMIT_NS):
            return 'late frame or receiver'
        if last is None:
            link.settimeout(LIMIT_NS/1e9)
            if announce:
                print('BENCH ONLY | receiving frames | no machine connection',flush=True)
        last=t


def run(folder):
    path=folder/'BENCH-LATCH.json'
    if path.exists():
        raise RuntimeError('Previous bench stop is latched. Inspect the scene and log before acknowledging')
    load(folder)
    rows=deque(maxlen=36000)
    receiver,worker=socket.socketpair(type=socket.SOCK_SEQPACKET)
    process=multiprocessing.get_context('spawn').Process(target=observe,args=(worker,folder))
    print('BENCH ONLY | starting, unmonitored during warmup | no machine output',flush=True)
    process.start()
    worker.close()
    try:
        try:
            reason=receive(receiver,rows)
        except KeyboardInterrupt:
            reason='operator ended test'
        except Exception as e:
            reason='receiver error '+repr(e)
        print('SIMULATED STOP LATCHED |',reason,flush=True)
        record={'simulation_only':True,'reason':reason,'unix_time':time.time(),'last_frames':stats(rows)}
        with path.open('x') as f:
            json.dump(record,f,indent=2)
        print(json.dumps(record['last_frames'],indent=2))
    finally:
        receiver.close()
        process.join(0.5)
        if process.is_alive():
            process.terminate()
            process.join(1)
        if process.is_alive():
            process.kill()
            process.join()
    return 2 if reason!='operator ended test' else 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    for name in ('calibrate','check','run','ack'):
        p=sub.add_parser(name)
        p.add_argument('folder',type=Path)
        if name=='calibrate':
            p.add_argument('--empty-bench-confirmed',action='store_true',required=True)
            p.add_argument('--fps',type=int,choices=[60,90,100,120],default=120)
            p.add_argument('--exposure-us',type=int,default=1500)
            p.add_argument('--gain',type=float,default=2.0)
            p.add_argument('--focus',type=float,default=0.5,help='lens position in diopters')
    a=parser.parse_args()
    if a.action=='calibrate':
        calibrate(a)
    elif a.action=='check':
        ref,mask,setup=load(a.folder)
        detector=Detector(ref,mask)
        print(f"Pixels with a contrast partner: {detector.pair_fraction:.1%}. Unpaired pixels use brightness only.")
        if detector.scan(ref)!=-1:
            raise RuntimeError('Reference check failed')
        im=np.array(Image.fromarray(ref).convert('RGB'))
        im[mask!=0]=(im[mask!=0]//2)+np.array([0,105,111],dtype=np.uint8)
        Image.fromarray(im).save(a.folder/'coverage.png')
        print(setup, int(mask.sum()),'selected pixels. Inspect coverage.png before the bench run.')
    elif a.action=='run':
        return run(a.folder)
    elif a.action=='ack':
        log=a.folder/'BENCH-LATCH.json'
        log.rename(a.folder/f'bench-{time.time_ns()}.json')
        print('Simulation log archived. Monitor remains off.')
    return 0


if __name__=='__main__':
    sys.exit(main())
