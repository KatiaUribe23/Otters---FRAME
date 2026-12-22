import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
import numpy as np
import handstop as hs
from core import Detector, H, W, depth_map, to_yuv, unpad
sys.path.insert(0, str(Path(__file__).parent/'pico'))
from guard import ARMING, RUN, STOPPED, Guard

ZONE = dict(line=[[100, 40], [660, 40], [660, 390], [100, 390]], ring_mm=80, mm_per_px=2.5)
MM = 2.5


def board(rgb=(196, 160, 118)):
    y, x = np.mgrid[0:H, 0:W]
    return np.array(rgb, np.float32)+(4*np.sin(x/9.)+3*np.sin(y/3.))[..., None]


class Base(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(1); self.im = board()
        self.ref = to_yuv(self.im); self.noise = np.full((H, W), 6, np.uint8); self.depth = depth_map(ZONE)
        self.d = Detector(self.ref, self.noise, self.depth, MM)

    def shot(self, im=None, sd=2.):
        f = to_yuv(np.clip(self.im if im is None else im, 0, 255)); f[:H] = np.clip(f[:H]+self.rng.normal(0, sd, (H, W)), 0, 255); return f

    def rect(self, x, y, w, h, c, im=None):
        im = (self.im if im is None else im).copy(); im[y:y+h, x:x+w] = c; return im

    def finger(self, mm, c=(120, 80, 56)):               # 16 mm wide, from the bottom edge
        n = round(mm/MM); return self.rect(300, 390-n, 7, n+40, c)

    def first(self, im, n=4):
        return next((i+1 for i in range(n) if self.d.scan(self.shot(im))), None)


class Detection(Base):
    def test_empty_is_quiet(self):
        self.assertFalse(any(self.d.scan(self.shot()) for _ in range(400)))

    def test_hand_stops_on_the_first_frame_finger_by_the_second(self):
        self.assertEqual(self.first(self.rect(300, 370, 34, 60, (120, 80, 56))), 1)
        self.d.rearm(self.ref); self.assertLessEqual(self.first(self.finger(35)), 2)
        self.d.rearm(self.ref); self.assertIsNone(self.first(self.finger(8)))

    def test_all_four_sides(self):
        for x, y, w, h in [(60, 200, 65, 30), (640, 200, 80, 30), (300, 10, 30, 55), (300, 370, 30, 60)]:
            self.d.rearm(self.ref); self.assertEqual(self.first(self.rect(x, y, w, h, (60, 45, 40))), 1)

    def test_chips_do_not_stop_even_many(self):
        for t in range(200):
            im = self.im.copy()
            for _ in range(60):
                x, y = self.rng.integers(80, 680), self.rng.integers(20, 410); im[y:y+self.rng.integers(1, 4), x:x+self.rng.integers(1, 4)] = self.rng.choice([40, 240])
            self.assertEqual(self.d.scan(self.shot(im)), 0, t)

    def test_large_loose_object_stops(self):
        self.assertTrue(self.first(self.rect(300, 366, 20, 18, (30, 30, 30))))

    def test_machine_area_is_ignored(self):
        self.assertIsNone(self.first(self.rect(200, 120, 300, 180, (20, 20, 20))))

    def test_waiting_hand_is_never_learned(self):        # rests with a fingertip 15 mm in for 40 s, then continues
        still = self.finger(15)
        for _ in range(4800): self.assertEqual(self.d.scan(self.shot(still)), 0)
        self.assertLessEqual(self.first(self.finger(35)), 2)

    def test_creeping_hand_is_caught(self):              # 85 mm wide at 2 mm/s
        for i in range(120*30):
            n = int(i/60/MM)
            if self.d.scan(self.shot(self.rect(300, 390-n, 34, n+40, (120, 80, 56)))): break
        else: self.fail('absorbed')
        self.assertLess(n*MM, 45)

    def test_settled_chips_are_learned(self):
        im = self.im.copy()
        for x in range(120, 640, 14): im[375:378, x:x+3] = 240
        for _ in range(600): self.assertEqual(self.d.scan(self.shot(im)), 0)
        self.assertLess(self.d.r.changed, 40)

    def test_soft_shadow_quiet_dark_object_not(self):
        s = self.im.copy(); s[360:420, 250:400] *= .8
        self.assertIsNone(self.first(s)); self.assertTrue(self.first(self.rect(250, 360, 60, 60, (45, 45, 47))))

    def test_light_frozen_and_covered(self):
        self.assertEqual([self.d.scan(self.shot(self.im*.45)) for _ in range(1)], [4])
        self.d.rearm(self.ref); f = self.shot(); self.assertEqual([self.d.scan(f) for _ in range(3)], [0, 0, 5])
        self.d.rearm(self.ref); self.assertTrue(self.d.scan(np.zeros_like(self.ref)))
        self.d.rearm(self.ref); self.assertFalse(any(self.d.scan(self.shot(self.im*(1-.0004*i))) for i in range(400)))

    def test_rearm_refuses_hand(self):
        self.assertTrue(self.d.rearm(self.shot(self.rect(300, 350, 34, 80, (120, 80, 56)), 0)))

    def test_padded_buffer(self):
        f = self.shot(self.rect(300, 370, 34, 60, (120, 80, 56))); p = np.zeros((H*3//2, W+64), np.uint8)
        p[:H, :W] = f[:H]; c = p[H:].reshape(H, (W+64)//2); c[:, :W//2] = f[H:].reshape(H, W//2)
        self.assertTrue(np.array_equal(unpad(p), f)); a = self.d.scan(f); r = (self.d.r.x, self.d.r.y, self.d.r.area)
        self.d.rearm(self.ref); self.assertEqual(self.d.scan(p), a); self.assertEqual((self.d.r.x, self.d.r.y, self.d.r.area), r)
        with self.assertRaises(ValueError): self.d.scan(f[:H])

    def test_bad_zones(self):
        for bad in [dict(mm_per_px=5), dict(ring_mm=20), dict(line=[[0, 0], [700, 0], [700, 400]]), dict(line=[[9, 9], [20, 20]])]:
            with self.assertRaises(ValueError): depth_map({**ZONE, **bad})


class Out(hs.NoOutput):
    def __init__(self): super().__init__(); self.on, self.beats, self.log = False, 0, []
    def allow(self): self.on = True; self.log.append('allow')
    def stop(self): self.on = False; self.log.append('stop')
    def beat(self): self.beats += 1


class Flow(Base):
    def setUp(self):
        super().setUp(); self.t, self.out = 10**9, Out(); self.m = hs.Monitor(self.d, self.out, 120, clock=lambda: self.t+12_000_000)

    def feed(self, im=None, n=1, gap=1):
        for _ in range(n): self.t += round(gap*1e9/120); self.m.frame(self.shot(im), self.t)

    def arm(self): self.out.asked = True; self.feed(n=40); self.assertTrue(self.out.on)
    def last(self):
        e = None
        while not self.m.events.empty(): e = self.m.events.get()
        return e

    def test_does_nothing_until_asked(self): self.feed(n=60); self.assertFalse(self.out.on or self.out.beats)

    def test_stop_latches_and_needs_a_new_request(self):
        self.arm(); self.feed(self.rect(300, 370, 34, 60, (120, 80, 56))); self.assertFalse(self.out.on); self.assertEqual(self.last()['reason'], 'hand or object entering')
        b = self.out.beats; self.feed(n=200); self.assertFalse(self.out.on); self.assertEqual(self.out.beats, b); self.arm()

    def test_will_not_arm_over_a_hand(self):
        self.out.asked = True; self.feed(self.rect(300, 350, 34, 80, (120, 80, 56)), n=60); self.assertNotIn('allow', self.out.log)

    def test_faults_stop(self):
        def late(): self.m.clock = lambda: self.t+90_000_000; self.feed()
        def back(): self.m.frame(self.shot(), self.t-1)
        def none(): self.m.frame(self.shot(), None)
        def odd(): self.m.frame(np.zeros((4, 4), np.uint8), self.t+8_333_333)
        def stall(): self.m.clock = lambda: self.t+200_000_000; self.m.overdue()
        def release(): self.out.asked = False; self.feed()
        for bad in [lambda: self.feed(gap=5), late, back, none, odd, stall, release]:
            self.setUp(); self.arm(); bad(); self.assertFalse(self.out.on, bad); self.assertEqual(self.last()['event'], 'STOP')
        self.setUp(); self.arm(); self.feed(gap=2); self.assertTrue(self.out.on)


class Watchdog(unittest.TestCase):
    def setUp(self): self.g, self.t, self.b, self.relay, self.ask = Guard(), 0, 0, False, False
    def go(self, ms, permit=0, beat=False, button=0):
        for _ in range(int(ms*10)):
            self.t += 100
            if beat and self.t % 8300 < 100: self.b ^= 1
            self.relay, self.ask = self.g.step(self.t, permit, self.b, button)
    def start(self): self.go(100); self.go(80, button=1); self.go(300); self.assertTrue(self.ask); self.go(700, 1, True); self.assertTrue(self.relay)

    def test_normal_and_stop(self):
        self.start(); self.go(.1, 0, True); self.assertFalse(self.relay or self.ask); self.go(2000, 1, True); self.assertFalse(self.relay)
    def test_dead_computer(self):
        self.start(); self.go(30, 1); self.assertTrue(self.relay); self.go(15, 1); self.assertFalse(self.relay)
    def test_jammed_button_and_stuck_permit(self):
        self.go(3000, 0, False, 1); self.assertFalse(self.ask); self.setUp(); self.go(100, 1); self.go(100, 1, True, 1); self.assertFalse(self.ask)
    def test_no_answer(self): self.go(100); self.go(80, button=1); self.go(6500); self.assertEqual(self.g.state, STOPPED)
    def test_needs_half_a_second_of_health(self): self.go(100); self.go(80, button=1); self.go(450, 1, True); self.assertEqual(self.g.state, ARMING)


class Setup(Base):
    def test_folder_cycle_and_output_gate(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t)/'a'; hs.save_setup(f, np.stack([self.shot() for _ in range(20)]), dict(fps=120, focus=.5))
            html = (f/'mark.html').read_text(); zid = html.split("id:'")[1][:16]
            (f/'zone.json').write_text(json.dumps({**ZONE, 'id': zid})); ref, noise, setup, zone, depth = hs.load(f); key = hs.zone_key(ref, zone)
            self.assertIn('first', hs.ready_for_output(f, key, False))
            hs.check(NS(folder=f)); self.assertTrue((f/'coverage.png').exists()); self.assertIn('sweep', hs.ready_for_output(f, key, True))
            w = Detector(ref, noise, np.full((H, W), 100, np.uint8), MM, area_mm2=1e9, reach_mm=1e9)
            for box, clash in [((250, 150, 200, 60), False), ((90, 150, 200, 60), True)]:
                seen = hs.record_sweep(w, ref, self.shot(self.rect(*box, (20, 20, 20)))) > 0
                np.savez(f/'sweep.npz', seen=seen, key=key); hs.check(NS(folder=f)); msg = hs.ready_for_output(f, key, True); self.assertEqual(msg is not None and 'crosses' in msg, clash)
            (f/'zone.json').write_text(json.dumps({**ZONE, 'id': 'other'}))
            with self.assertRaises(SystemExit): hs.load(f)


if __name__ == '__main__':
    unittest.main()
