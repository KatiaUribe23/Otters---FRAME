"""Overhead hand-entry stop for a CNC router. Raspberry Pi 5 + Camera Module 3, no printed pattern.

SUPPLEMENTARY stop only. It is not a certified safety device and must never replace the E-stop, guards or lockout.
The software can only allow or remove a run signal. It never starts or resumes a machine.
"""
import argparse
import base64
from collections import deque
import io
import json
import os
from pathlib import Path
import queue
import select
import sys
import threading
import time
import numpy as np
from PIL import Image, ImageDraw
from core import CODES, DEFAULTS, Detector, H, HERE, W, depth_map, fingerprint, noise_map, to_rgb, to_yuv, unpad

PERMIT, BEAT, ARM = 17, 27, 22          # Raspberry Pi GPIO numbers (BCM), see README wiring table
MAX_AGE_NS = 50_000_000                 # a picture older than this is treated as a fault
GAP_FRAMES = 3.2                        # stop after about three missing frames
PROBES = {'light skin': (232, 192, 168), 'medium-light skin': (212, 162, 128), 'medium skin': (178, 126, 92), 'brown skin': (126, 84, 58), 'dark skin': (72, 48, 38),
          'black glove': (34, 34, 38), 'blue glove': (62, 104, 176), 'leather glove': (206, 176, 128), 'grey glove': (150, 150, 152), 'white glove': (232, 232, 228)}


def now():
    return time.clock_gettime_ns(getattr(time, 'CLOCK_BOOTTIME', time.CLOCK_MONOTONIC))


# ---------------------------------------------------------------- outputs
class NoOutput:
    """Bench mode: same behaviour, nothing driven."""
    def __init__(self):
        self.asked = False
    def allow(self): pass
    def stop(self): pass
    def beat(self): pass
    def wants_run(self): return self.asked
    def dropped(self): self.asked = False
    def close(self): pass


class PicoLink:
    """Two outputs (level + heartbeat) and one input to the watchdog Pico."""
    def __init__(self):
        import lgpio
        self.io, self.h, self.level = lgpio, None, 0
        for n in range(16):             # the header chip has moved between kernel versions, so look it up by name
            try:
                h = lgpio.gpiochip_open(n)
            except Exception:
                continue
            if 'rp1' in str(lgpio.gpio_get_chip_info(h)).lower():
                self.h = h
                break
            lgpio.gpiochip_close(h)
        if self.h is None:
            raise RuntimeError('Raspberry Pi 5 GPIO chip not found')
        lgpio.gpio_claim_output(self.h, PERMIT, 0)
        lgpio.gpio_claim_output(self.h, BEAT, 0)
        lgpio.gpio_claim_input(self.h, ARM, lgpio.SET_PULL_DOWN)
    def allow(self): self.io.gpio_write(self.h, PERMIT, 1)
    def stop(self): self.io.gpio_write(self.h, PERMIT, 0)
    def beat(self):
        self.level ^= 1
        self.io.gpio_write(self.h, BEAT, self.level)
    def wants_run(self): return self.io.gpio_read(self.h, ARM) == 1
    def dropped(self): pass
    def close(self):
        self.stop()
        self.io.gpiochip_close(self.h)


# ---------------------------------------------------------------- per-frame logic
class Monitor:
    """stopped -> learning -> settling -> armed -> stopped. The stop signal is written before anything else happens."""
    LEARN, SETTLE = 16, 12
    def __init__(self, det, out, fps, events=None, clock=now):
        self.det, self.out, self.fps, self.clock = det, out, fps, clock
        self.events = events if events is not None else queue.SimpleQueue()
        self.state, self.last, self.prev_ask, self.pics, self.n = 'stopped', None, False, [], 0
        self.lat = deque(maxlen=20000)
        self.lock = threading.Lock()
        out.stop()

    def halt(self, why, pic=None, **more):
        self.out.stop()                                     # first, always
        with self.lock:
            was, self.state = self.state, 'stopped'
            self.out.stop()                                 # again under the lock, in case arming finished in between
        if was != 'stopped':
            self.events.put(dict(event='STOP' if was == 'armed' else 'not armed', reason=why, picture=None if pic is None else unpad(pic), time=time.time(), **more))
            self.out.dropped()

    def frame(self, yuv, stamp):
        try:
            self._frame(yuv, stamp)
        except Exception as e:                              # any surprise means stop
            self.halt('software fault: '+repr(e))

    def _frame(self, yuv, stamp):
        last, self.last = self.last, stamp
        ask = bool(self.out.wants_run())
        rising, self.prev_ask = ask and not self.prev_ask, ask
        if self.state == 'stopped':
            if rising:
                self.pics, self.state = [], 'learning'
            return
        if not ask:
            return self.halt('run request removed')
        if not isinstance(stamp, int) or last is None or stamp <= last:
            return self.halt('camera timestamp fault')
        if (stamp-last)*self.fps > GAP_FRAMES*1e9:
            return self.halt('camera skipped frames')
        if not 0 <= self.clock()-stamp <= MAX_AGE_NS:
            return self.halt('picture arrived too late')
        if self.state == 'learning':
            self.pics.append(unpad(yuv))
            if len(self.pics) >= self.LEARN:
                code = self.det.rearm(np.median(self.pics, 0).astype(np.uint8))
                self.pics, self.n = [], 0
                if code:
                    r = self.det.r
                    return self.halt('border does not match the setup picture: clean it, look for objects, or run snap again', yuv, at=[r.x, r.y])
                self.state = 'settling'
            return
        code = self.det.scan(yuv)
        if code:
            self.out.stop()
            r, t = self.det.r, self.clock()
            return self.halt(CODES[code], yuv, at=[r.x, r.y], area_mm2=round(r.area), picture_to_stop_ms=round((t-stamp)/1e6, 2))
        if self.state == 'settling':
            self.n += 1
            if self.n < self.SETTLE:
                return
            with self.lock:
                if self.state != 'settling':                # stopped meanwhile by the other thread
                    return
                self.state = 'armed'
                self.out.allow()
            self.events.put(dict(event='armed', reason='border learned and clear', time=time.time()))
        self.out.beat()
        self.lat.append(self.clock()-stamp)

    def overdue(self):
        """Called from another thread. The Pico makes the same check independently."""
        if self.state != 'stopped' and self.last is not None and self.clock()-self.last > MAX_AGE_NS+GAP_FRAMES*1e9/self.fps:
            self.halt('camera stopped sending pictures')


# ---------------------------------------------------------------- camera
def open_camera(setup):
    from picamera2 import Picamera2
    from libcamera import controls
    cam, fps = Picamera2(), setup['fps']
    modes = [m for m in cam.sensor_modes if m['fps'] >= fps-.5 and m['size'][0] >= W and m['size'][1] >= H]
    if not modes:
        raise RuntimeError(f'No {fps} FPS camera mode')
    mode = max(modes, key=lambda m: (m['size'][0], m['fps']))
    us = round(1e6/fps)
    ctl = {'FrameDurationLimits': (us, us), 'NoiseReductionMode': controls.draft.NoiseReductionModeEnum.Off}
    if 'AfMode' in cam.camera_controls:
        ctl.update(AfMode=controls.AfModeEnum.Manual, LensPosition=setup['focus'])
    if 'exposure_us' in setup:
        ctl.update(AeEnable=False, ExposureTime=setup['exposure_us'], AnalogueGain=setup['gain'], AwbEnable=False, ColourGains=tuple(setup['colour_gains']))
    cam.configure(cam.create_video_configuration(main={'size': (W, H), 'format': 'YUV420'}, sensor={'output_size': mode['size'], 'bit_depth': mode['bit_depth']},
                                                 buffer_count=6, queue=False, controls=ctl))
    got = cam.camera_configuration()
    if tuple(got['main']['size']) != (W, H) or got['main']['format'] != 'YUV420':
        raise RuntimeError('Unexpected camera output')
    sensor = dict(model=cam.camera_properties.get('Model', '?'), size=list(got['sensor']['output_size']))
    if setup.setdefault('sensor', sensor) != sensor:
        raise RuntimeError('Camera or mode changed. Run snap again')
    return cam


def grab(cam, n):
    return np.stack([unpad(cam.capture_array('main')) for _ in range(n)])


def snap(a):
    if a.folder.exists():
        raise SystemExit('Use a new folder name for each setup')
    setup = dict(fps=a.fps, focus=a.focus)
    cam = open_camera(setup)
    try:                                                    # let the camera choose light and colour once, then lock them
        cam.start(show_preview=False); time.sleep(2)
        m = cam.capture_metadata()
        total = m['ExposureTime']*m['AnalogueGain']
        us = int(min(m['ExposureTime'], a.max_exposure_us))
        setup.update(exposure_us=us, gain=round(min(12., max(1., total/us)), 3), colour_gains=[round(float(v), 4) for v in m['ColourGains']])
    finally:
        cam.close()
    cam = open_camera(setup)
    try:
        cam.start(show_preview=False); time.sleep(1)
        pics = grab(cam, 40)
    finally:
        cam.close()
    save_setup(a.folder, pics, setup)
    if total/us > 12:
        print('Too dark for a sharp picture. Add light and run snap again.')
    print(f"Exposure {setup['exposure_us']} us, gain {setup['gain']}. Open {a.folder/'mark.html'}, trace the outer line, save zone.json into {a.folder}")


def save_setup(folder, pics, setup):
    ref = np.median(pics, 0).astype(np.uint8)
    noise = noise_map(pics, ref)
    setup['tc'] = int(np.clip(np.ceil(3*np.median(pics[:, H:].astype(np.float32).std(0))), DEFAULTS['tc'], 16))
    folder.mkdir(parents=True)
    np.savez_compressed(folder/'setup.npz', ref=ref, noise=noise, setup=json.dumps(setup))
    b = io.BytesIO(); Image.fromarray(to_rgb(ref)).save(b, 'PNG')
    (folder/'mark.html').write_text((HERE/'mark.template').read_text().replace('@@IMG@@', base64.b64encode(b.getvalue()).decode()).replace('@@ID@@', fingerprint(ref, setup)))


def load(folder):
    with np.load(folder/'setup.npz', allow_pickle=False) as f:
        ref, noise, setup = f['ref'], f['noise'], json.loads(f['setup'].item())
    zone = json.loads((folder/'zone.json').read_text())
    if zone['id'] != fingerprint(ref, setup):
        raise SystemExit('zone.json belongs to a different snap. Trace the line again in mark.html')
    return ref, noise, setup, zone, depth_map(zone)


def zone_key(ref, zone):
    return fingerprint(ref, zone)


# ---------------------------------------------------------------- commissioning
def sweep(a):
    """Watch the machine run its full travel with nobody near it, and mark everything it covers."""
    ref, noise, setup, zone, depth = load(a.folder)
    whole = Detector(ref, noise, np.full((H, W), 100, np.uint8), zone['mm_per_px'], tc=setup['tc'], area_mm2=1e9, reach_mm=1e9)
    cam = open_camera(setup); seen = np.zeros((H, W), np.uint16)
    print(f'Move every axis to its full travel, hose attached, no cutting, nobody near. Recording {a.seconds} s ...', flush=True)
    try:
        cam.start(show_preview=False); time.sleep(1); end = time.time()+a.seconds
        while time.time() < end:
            seen += record_sweep(whole, ref, unpad(cam.capture_array('main')))
    finally:
        cam.close()
    np.savez_compressed(a.folder/'sweep.npz', seen=seen >= 2, key=zone_key(ref, zone))
    clash = int(np.count_nonzero((seen >= 2) & (depth > 0)))
    print('Machine stays clear of the border.' if not clash else f'The machine covers {clash} border pixels. Run check to see where.')


def record_sweep(whole, ref, pic):
    whole.rearm(ref); whole.scan(pic)
    return (whole.masks()[1] > 0).astype(np.uint16)


def paste(rgb, tip, inward, along, mmpp, tone, wide, depth_mm):
    """Draw a rounded test bar coming in across the outer line."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v = xx-tip[0], yy-tip[1]
    q = np.abs(u*along[0]+v*along[1])*mmpp; d = (u*inward[0]+v*inward[1])*mmpp
    r = wide/2; dist = np.where(d > depth_mm-r, np.hypot(q, d-depth_mm+r), q)
    al = np.clip((r-dist)/mmpp+.5, 0, 1)*(d > -160)
    shade = 1-.3*np.clip(q/r, 0, 1)**2
    return rgb*(1-al[..., None])+np.array(tone, np.float32)*(al*shade)[..., None]


def coverage(ref, noise, setup, zone, depth, step_mm=60, light=.85):
    """Try simulated fingers and hands of ten colours around the real picture of the border."""
    det = Detector(ref, noise, depth, zone['mm_per_px'], tc=setup['tc'])
    rgb, mm = to_rgb(ref).astype(np.float32), zone['mm_per_px']
    line = np.array(zone['line'], float)
    area = np.sum(line[:, 0]*np.roll(line[:, 1], -1)-np.roll(line[:, 0], -1)*line[:, 1])
    rng, spots = np.random.default_rng(0), []
    for p, q in zip(line, np.roll(line, -1, 0)):
        length = np.hypot(*(q-p)); t = (q-p)/length; inward = np.array([-t[1], t[0]])*np.sign(area)
        for s in np.arange(step_mm/2, length*mm, step_mm)/mm:
            c = p+t*s; at = (c+inward*12/mm).astype(int)
            if not (0 <= at[0] < W and 0 <= at[1] < H):
                continue
            if not depth[at[1], at[0]]:
                spots.append(dict(at=c.tolist(), blind=True)); continue
            miss = dict(finger=[], hand=[])
            for name, tone in PROBES.items():
                for kind, wide in [('finger', 16), ('hand', 85)]:
                    det.rearm(ref); hit = 0
                    pic = to_yuv(np.clip(paste(rgb, c, inward, t, mm, np.array(tone)*light, wide, 45), 0, 255))
                    for _ in range(2):
                        n = pic.copy(); n[:H] = np.clip(n[:H]+rng.integers(-2, 3, (H, W)), 0, 255).astype(np.uint8)
                        hit = hit or det.scan(n)
                    if not hit:
                        miss[kind].append(name)
            spots.append(dict(at=c.tolist(), blind=False, **miss))
    return spots


def check(a):
    ref, noise, setup, zone, depth = load(a.folder)
    swept, key = np.zeros((H, W), bool), zone_key(ref, zone)
    have = (a.folder/'sweep.npz').exists()
    if have:
        with np.load(a.folder/'sweep.npz', allow_pickle=False) as f:
            have = f['key'].item() == key; swept = f['seen'] if have else swept
    spots = coverage(ref, noise, setup, zone, depth)
    im = to_rgb(ref).astype(np.float32); band = depth > 0
    im[band] = im[band]*.6+np.array([0, 90, 85])*.4*2
    im[swept & band] = (255, 40, 200)
    pic = Image.fromarray(np.clip(im, 0, 255).astype(np.uint8)).resize((W*2, H*2)); g = ImageDraw.Draw(pic)
    for s in spots:
        x, y = s['at'][0]*2, s['at'][1]*2
        col = (120, 120, 120) if s['blind'] else (230, 40, 40) if s['hand'] else (245, 180, 30) if s['finger'] else (50, 210, 90)
        g.ellipse((x-9, y-9, x+9, y+9), fill=col, outline='white')
    pic.save(a.folder/'coverage.png')
    seen = [s for s in spots if not s['blind']]
    out = dict(key=key, spots=len(spots), blind=len(spots)-len(seen), weak_hand=sum(bool(s['hand']) for s in seen), weak_finger=sum(bool(s['finger']) for s in seen),
               missed_colours=sorted({n for s in seen for n in s['hand']+s['finger']}), sweep_done=have, sweep_clash_px=int(np.count_nonzero(swept & band)))
    (a.folder/'check.json').write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2)); print('Look at', a.folder/'coverage.png', '| green: all test colours seen, amber: some fingers missed, red: a hand missed, grey: not watched, pink: machine crosses here')
    if out['weak_hand'] or out['weak_finger']:
        print('Fix weak spots with a plain strip of matte blue tape or paint (no pattern needed), then snap again.')


def ready_for_output(folder, key, accept_weak):
    try:
        c = json.loads((folder/'check.json').read_text())
    except FileNotFoundError:
        return 'Run sweep and check first'
    if c['key'] != key:
        return 'The zone changed. Run sweep and check again'
    if not c['sweep_done']:
        return 'Run sweep, then check'
    if c['sweep_clash_px'] > 20:
        return 'The machine or hose crosses the border. Move the line or mark a blind area and guard that side'
    if (c['weak_hand'] or c['blind']) and not accept_weak:
        return f"{c['weak_hand']} weak and {c['blind']} unwatched spots. Fix them, or physically guard them and add --accept-weak"
    return None


# ---------------------------------------------------------------- run
def percentiles(ns):
    return dict(zip(('p50', 'p99', 'max'), np.round(np.percentile(np.array(ns)/1e6, [50, 99, 100]), 2).tolist())) if len(ns) else {}


def write_event(folder, e):
    pic = e.pop('picture', None); name = time.strftime('%Y%m%d-%H%M%S')
    if pic is not None:
        im = Image.fromarray(to_rgb(pic))
        if 'at' in e:
            x, y = e['at']; ImageDraw.Draw(im).ellipse((x-22, y-22, x+22, y+22), outline=(255, 40, 40), width=3)
        (folder/'stops').mkdir(exist_ok=True); im.save(folder/'stops'/f'{name}.png'); e['saved'] = f'stops/{name}.png'
    with (folder/'events.jsonl').open('a') as f:
        f.write(json.dumps(e)+'\n')
    print(time.strftime('%H:%M:%S'), e['event'].upper(), '|', e['reason'], *(f'| {k} {e[k]}' for k in ('at', 'picture_to_stop_ms', 'saved') if k in e), flush=True)


def run(a):
    ref, noise, setup, zone, depth = load(a.folder)
    if a.output == 'pico':
        problem = ready_for_output(a.folder, zone_key(ref, zone), a.accept_weak)
        if problem:
            raise SystemExit(problem)
    try:
        os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(50))         # before the camera threads start
    except (PermissionError, AttributeError):
        print('Not running with real-time priority. Use sudo for steadier timing.')
    from picamera2 import MappedArray
    out = PicoLink() if a.output == 'pico' else NoOutput()
    det = Detector(ref, noise, depth, zone['mm_per_px'], tc=setup['tc'])
    cam = None
    try:
        mon = Monitor(det, out, setup['fps'])
        cam = open_camera(setup)
        def cb(req):
            with MappedArray(req, 'main') as m:
                mon.frame(m.array, req.get_metadata().get('SensorTimestamp'))
        cam.pre_callback = cb
        cam.start(show_preview=False)
        print('Supplementary stop only. Keep the E-stop within reach.')
        print('Press the Pico button to arm.' if a.output == 'pico' else 'BENCH MODE, nothing is wired. Press Enter to arm, Ctrl+C to quit.', flush=True)
        while True:
            mon.overdue()
            try:
                write_event(a.folder, mon.events.get(timeout=.01))
            except queue.Empty:
                pass
            if a.output == 'none' and sys.stdin.isatty() and select.select([sys.stdin], [], [], 0)[0]:
                sys.stdin.readline(); out.asked = True
    except KeyboardInterrupt:
        print('\nPicture time stamp to decision, ms:', percentiles(list(mon.lat)))
    finally:
        out.stop()
        if cam is not None:
            cam.close()
        out.close()


def distance(a):
    """Planning arithmetic in the style of ISO 13855. Not a compliance calculation."""
    for name, stop in [('axes stopped', a.axis_stop_ms), ('spindle stopped', a.spindle_stop_ms)]:
        t = (a.detect_ms+stop)/1000; s = 2000*t
        s = s if s <= 500 else max(500, 1600*t)
        lift = a.radius_mm*a.reach_height_mm/a.camera_height_mm
        print(f'{name:16s} hand travels {s:6.0f} mm + detection depth 25 + overhead-view error {lift:.0f} = keep the outer line {s+25+lift:.0f} mm from the cutter')


def main():
    p = argparse.ArgumentParser(description=__doc__); s = p.add_subparsers(dest='cmd', required=True)
    q = s.add_parser('snap', help='take the setup picture, border clean and empty'); q.add_argument('folder', type=Path)
    q.add_argument('--fps', type=int, default=120); q.add_argument('--focus', type=float, default=.55, help='1 / distance in metres'); q.add_argument('--max-exposure-us', type=int, default=2000)
    q = s.add_parser('sweep', help='record where the machine moves'); q.add_argument('folder', type=Path); q.add_argument('--seconds', type=int, default=60)
    q = s.add_parser('check', help='test colours around the border'); q.add_argument('folder', type=Path)
    q = s.add_parser('run'); q.add_argument('folder', type=Path); q.add_argument('--output', choices=['none', 'pico'], default='none'); q.add_argument('--accept-weak', action='store_true')
    q = s.add_parser('distance', help='how far the line must be from the cutter'); q.add_argument('--detect-ms', type=float, required=True); q.add_argument('--axis-stop-ms', type=float, required=True)
    q.add_argument('--spindle-stop-ms', type=float, required=True); q.add_argument('--camera-height-mm', type=float, default=1700); q.add_argument('--reach-height-mm', type=float, default=200); q.add_argument('--radius-mm', type=float, default=700)
    a = p.parse_args()
    {'snap': snap, 'sweep': sweep, 'check': check, 'run': run, 'distance': distance}[a.cmd](a)


if __name__ == '__main__':
    main()
