"""Whole chain on the simulated running CNC: picture -> detector -> Pi logic -> watchdog Pico -> relay. Optional film of it.
Camera delay (12 ms), relay opening (8 ms) and machine deceleration (150 ms) are ASSUMED here. Measure your own."""
import argparse
import sys
import subprocess
import cv2
import numpy as np
import handstop as hs
from core import H, HERE, W
from sim import FPS, METAL, SLEEVES, TONES, WOOD, Running
sys.path.insert(0, str(HERE/'pico'))
from guard import Guard

CAMERA_US, RELAY_US, BRAKE_S = 12000, 8000, .15


class Wires(hs.NoOutput):
    def __init__(self): super().__init__(); self.p = self.b = 0
    def allow(self): self.p = 1
    def stop(self): self.p = 0
    def beat(self): self.b ^= 1
    def wants_run(self): return self.asked
    def dropped(self): pass


class Rig:
    def __init__(self, **kw):
        self.cnc = Running(**kw); self.w = Wires(); self.g = Guard(); self.us = 0; self.i = 0
        self.m = hs.Monitor(self.cnc.d, self.w, FPS, clock=lambda: self.us*1000)
        self.relay, self.opened, self.speed, self.press, self.dead = False, None, 0., 0, False

    def step(self, arm=None):
        """One camera period. The Pico runs every 100 us inside it; the Pi answers 12 ms after the picture."""
        self.speed = min(1., self.speed+.03) if self.relay else max(0., self.speed-1/FPS/BRAKE_S)
        self.cnc.t += self.speed/FPS-(1/FPS if self.speed > 0 else 0)
        pic = self.cnc.frame(arm, moving=self.speed > 0); stamp = self.us
        self.i += 1; end = round(self.i*1e6/FPS)
        if not hasattr(self, 'due'): self.due = []
        if not self.dead: self.due.append((stamp+CAMERA_US, pic, stamp))
        while self.us < end:
            self.us += 100
            while self.due and self.due[0][0] <= self.us:
                _, q, s = self.due.pop(0); self.m.frame(q, s*1000)
            was = self.relay
            self.relay, self.w.asked = self.g.step(self.us, self.w.p, self.w.b, self.press)
            if was and not self.relay: self.opened = self.us+RELAY_US
        return self.cnc.rgb

    def start(self):
        for _ in range(20): self.step()
        self.press = 1
        for _ in range(10): self.step()
        self.press = 0
        for _ in range(150):
            self.step()
            if self.relay: return
        raise RuntimeError('did not arm: '+self.g.why)


def reach(t, speed, u=.32, side='front', pose='open', tone='skin 3'):
    x = 134+500*u; pos = speed*1000/2.9*t                         # pixels past the line at time t
    return dict(tip=(x, 392-pos), ang=np.pi/2+.18, tone=TONES[tone], sleeve=SLEEVES[0], pose=pose, mm=2.9, move=speed*1.5/2.9)


def trials(n):
    rng, rows = np.random.default_rng(5), []
    for k in range(n):
        r = Rig(seed=k, color=[WOOD, METAL][k % 2], tape=k % 4 > 1); r.start()
        for _ in range(int(rng.integers(20, 80))): r.step()
        if not r.relay: rows.append((None, 'early stop', 0, k % 4 > 1)); continue
        v, pose, tone = rng.uniform(.3, 2), ['finger', 'open', 'fist'][k % 3], list(TONES)[int(rng.integers(6))]
        t0 = r.us+20000; u = rng.uniform(.2, .8)
        while r.relay and r.us-t0 < 400000: r.step(reach((r.us-t0)/1e6, v, u, pose=pose, tone=tone))
        rows.append(((r.opened-t0)/1000 if r.opened else None, f'{pose}, {tone}, {v:.2f} m/s', v, k % 4 > 1))
    for tape in (False, True):
        g = [q for q in rows if q[3] == tape]; ok = [q[0] for q in g if q[0] is not None]; mm = [q[0]*q[2] for q in g if q[0] is not None]
        print(f"{'plain blue tape' if tape else 'bare table'}, hand reaches in while cutting: relay opened {len(ok)}/{len(g)} | ms after crossing: median {np.median(ok):.0f}, worst {max(ok):.0f} | mm past the line: median {np.median(mm):.0f}, worst {max(mm):.0f}")
    for q in rows:
        if q[0] is None: print('  NOT COUNTED OR MISSED:', q[1])
    r = Rig(seed=90); r.start(); t = r.us; r.dead = True
    while r.relay and r.us-t < 500000: r.step()
    print(f'Pi crashes while cutting: relay opened after {(r.opened-t)/1000:.0f} ms ({r.g.why})')
    for _ in range(100): r.step()
    print('stays stopped afterwards:', not r.relay)


def film(path):
    r = Rig(seed=4, rate=220); r.start(); S = 2; frames, note = [], None
    font = cv2.FONT_HERSHEY_SIMPLEX; line = np.int32(r.cnc.sc.zone['line']); t0 = r.us+int(3.2e6)
    def draw(rgb, slow):
        im = np.clip(rgb, 0, 255).astype(np.uint8)[..., ::-1].copy(); b = r.cnc.sc.depth > 0
        col = np.array([60, 60, 235] if r.opened else [170, 190, 30]); im[b] = (im[b]*.74+col*.26).astype(np.uint8)
        im = cv2.resize(im, (W*S, H*S), interpolation=cv2.INTER_CUBIC)
        if note:
            cv2.circle(im, (note['at'][0]*S, note['at'][1]*S), 34, (40, 40, 240), 4, cv2.LINE_AA)
        stop = r.opened is not None and r.us >= r.opened-RELAY_US
        cv2.rectangle(im, (0, 0), (W*S, 58), (28, 28, 28), -1)
        cv2.putText(im, 'STOPPED: '+note['reason'] if stop and note else 'CNC RUNNING, chips ignored', (24, 39), font, .95, (90, 90, 255) if stop else (150, 230, 120), 2, cv2.LINE_AA)
        cv2.putText(im, f'SIMULATION  {"1/8 speed" if slow else "real time"}', (W*S-430, 39), font, .85, (225, 225, 225), 2, cv2.LINE_AA)
        if r.us > t0:
            now_ms = ((r.opened if stop else r.us)-t0)/1000
            cv2.putText(im, f'{"relay open" if stop else "hand past line"} {now_ms:.0f} ms', (24, H*S-26), font, 1., (255, 255, 255), 5, cv2.LINE_AA)
            cv2.putText(im, f'{"relay open" if stop else "hand past line"} {now_ms:.0f} ms', (24, H*S-26), font, 1., (30, 30, 30), 2, cv2.LINE_AA)
        return im
    keep = []; hold = None
    while hold is None or r.us < hold:
        t = (r.us-t0)/1e6; p = reach(min(t, .085), 1.2) if t > -.35 else None
        rgb = r.step(p)
        while not r.m.events.empty():
            e = r.m.events.get()
            if e['event'] == 'STOP': note = e; hold = r.us+int(1.6e6)
        im = draw(rgb, False)
        if r.i % 4 == 0: frames.append(im)
        if -.05 < t < .2: keep.append(draw(rgb, True))
        if r.us > t0+2e6: raise RuntimeError('not stopped')
    for k in keep: frames += [k]*2
    frames += [frames[-1]]*30
    f = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W*S}x{H*S}', '-r', '30', '-i', '-', '-c:v', 'libx264', '-crf', '21', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', path], stdin=subprocess.PIPE)
    for k in frames: f.stdin.write(k.tobytes())
    f.stdin.close(); f.wait(); print('film', path, round(len(frames)/30, 1), 's, relay opened', round((r.opened-t0)/1000), 'ms after the crossing')


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('--trials', type=int, default=24); a.add_argument('--film'); a = a.parse_args()
    if a.film: film(a.film)
    else: trials(a.trials)
