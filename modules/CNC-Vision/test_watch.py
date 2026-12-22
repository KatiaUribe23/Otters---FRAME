import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
import monitor as app
from detector import Detector, SIZE, W, H, COUNT, DELTA, validate, load, fingerprint
from lab import scene, replay, POLYS


class Visual(unittest.TestCase):
    def setUp(self):
        self.ref,self.mask=scene()
        self.d=Detector(self.ref,self.mask)

    def test_crossing_and_known_failures(self):
        data=replay()
        self.assertEqual(next(i for i,item in enumerate(data['cross']) if item),22)
        self.assertFalse(any(data['shadow']))
        self.assertTrue(any(replay(False)['shadow']))
        self.assertFalse(any(data['hidden']) or any(data['gantry']))

    def test_sensitivity_and_shadow_filter(self):
        self.assertGreater(self.d.pair_fraction,.99)
        self.assertEqual(self.d.scan(self.ref//2),-1)
        self.assertGreaterEqual(self.d.scan(np.zeros_like(self.ref)),0)
        self.assertGreaterEqual(self.d.scan(255-self.ref),0)

    def test_four_entries_sustained_dark_or_light(self):
        for y,x in [(40,376),(375,376),(200,160),(200,590)]:
            for level in (0,80,123,189,255):
                f=self.ref.copy()
                f[y:y+16,x:x+16]=level
                for _ in range(10):
                    self.assertNotEqual(self.d.scan(f),-1)

    def test_unseen_interior(self):
        f=self.ref.copy()
        f[100:200,200:350]=10
        self.assertEqual(self.d.scan(f),-1)

    def test_boundary(self):
        ref=np.full(SIZE,128,np.uint8)
        d=Detector(ref,np.ones_like(ref))
        for sign in (-1,1):
            f=ref.copy()
            f[0,:COUNT-1]=128+sign*DELTA
            self.assertEqual(d.scan(f),-1)
            f[0,COUNT-1]=128+sign*(DELTA-1)
            self.assertEqual(d.scan(f),-1)
            f[0,COUNT-1]=128+sign*DELTA
            self.assertEqual(d.scan(f),0)

    def test_padded_buffers(self):
        f=np.zeros((H*3//2,W+64),np.uint8)
        f[:H,:W]=self.ref
        self.assertEqual(self.d.scan(f[:H,:W]),-1)
        f[90:120,160:172]=0
        self.assertGreaterEqual(self.d.scan(f[:H,:W]),0)
        for bad in [f,f[:H,W-1::-1],self.ref.astype(np.int16),self.ref.T]:
            with self.assertRaises(ValueError):
                self.d.scan(bad)

    def test_random_scalar_equivalence(self):
        self.d=Detector(self.ref,self.mask,pattern=False)
        rng=np.random.default_rng(752)
        for i in range(100):
            f=self.ref.copy()
            x,y=map(int,[rng.integers(W),rng.integers(H)])
            f[y:y+12,x:x+13]=rng.integers(256)
            delta=np.abs(f.astype(np.int16)-self.ref)
            yes=(delta>=DELTA)&(self.mask>0)
            hit=np.argwhere(yes.reshape(H//8,8,W//16,16).sum(axis=(1,3))>=COUNT)
            self.assertEqual(self.d.scan(f),-1 if not len(hit) else int(hit[0,0]*8*W+hit[0,1]*16))

    def test_bad_zones(self):
        for p in [[],[[[2,2],[3,3],[3,4]]],[[[0,0],[0,H],[W,0]]]]:
            with self.assertRaises(ValueError):
                validate(self.ref,p)
        with self.assertRaises(ValueError):
            validate(np.full(SIZE,120,np.uint8),POLYS)

    def test_reference_binding(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)/'shot'
            setup={'fps':120}
            app.write_reference(folder,self.ref,setup)
            zones={'id':fingerprint(self.ref,setup),'polygons':POLYS}
            (folder/'zones.json').write_text(json.dumps(zones))
            self.assertTrue(np.array_equal(load(folder)[1],self.mask))
            zones['id']='old'
            (folder/'zones.json').write_text(json.dumps(zones))
            with self.assertRaises(ValueError):
                load(folder)

    def test_camera_callback_with_mock(self):
        from contextlib import nullcontext
        first=self.ref.copy()
        first[40:60,280:325]=0
        for kind,pic in [('trip',first),('sample',self.ref)]:
            class Cam:
                def start(me,**kwargs):
                    request=SimpleNamespace(get_metadata=lambda:{'SensorTimestamp':app.now()-1000000})
                    for _ in range(3):
                        me.pre_callback(request)
                    if kind=='sample':
                        me.pre_callback(SimpleNamespace(get_metadata=lambda:{}))
                def close(me):
                    pass
            module=SimpleNamespace(MappedArray=lambda *a:nullcontext(SimpleNamespace(array=pic)))
            with patch.dict('sys.modules',picamera2=module),patch.object(app,'camera',return_value=Cam()),patch.object(app,'load',return_value=(self.ref,self.mask,{'fps':2})):
                a,b=socket.socketpair(type=socket.SOCK_SEQPACKET)
                with a,b:
                    app.observe(b,None)
                    self.assertEqual(json.loads(a.recv(4096))['kind'],kind)
                    if kind=='sample':
                        self.assertEqual(json.loads(a.recv(4096))['kind'],'fault')


class Receiver(unittest.TestCase):
    def test_timing(self):
        stamp=1_000_000_000
        self.assertIsNone(app.stamp_problem(stamp,stamp-8333333,stamp+10000000,120))
        for s,l,t in [(None,None,stamp),(stamp,stamp,stamp),(stamp,stamp-16666666,stamp),
                      (stamp,None,stamp+51000000),(stamp,None,stamp-1),(0,None,stamp)]:
            self.assertTrue(app.stamp_problem(s,l,t,120))

    def test_dead_worker_and_timeout(self):
        a,b=socket.socketpair(type=socket.SOCK_SEQPACKET)
        with a,b:
            self.assertIn('timeout',app.receive(a,[],0.01))
            b.close()
            self.assertIn('disconnected',app.receive(a,[],0.01))

    def test_worker_stall(self):
        a,b=socket.socketpair(type=socket.SOCK_SEQPACKET)
        with a,b:
            app.send(b,'sample',stamp=app.now(),done=app.now(),scan=1000)
            self.assertEqual(app.receive(a,[],announce=False),'no frame heartbeat')

    def test_latch(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            (path/'BENCH-LATCH.json').write_text('{}')
            with self.assertRaisesRegex(RuntimeError,'latched'):
                app.run(path)

    def test_trip_before_clear(self):
        a,b=socket.socketpair(type=socket.SOCK_SEQPACKET)
        with a,b:
            app.send(b,'trip',stamp=app.now(),done=app.now(),scan=1000,tile=[1,2])
            app.send(b,'sample',stamp=app.now(),done=app.now(),scan=1000)
            self.assertIn('visual change',app.receive(a,[]))


if __name__=='__main__':
    unittest.main()
