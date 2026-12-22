from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
import bench
import monitor
from lab import scene,POLYS


class OnDeviceDiagnostics(unittest.TestCase):
    def setUp(self):
        self.ref,self.mask=scene()
        self.test=self.ref.copy()
        self.test[40:56,220:250]=110

    def get(self,i):
        return bench.Trial(self.ref,self.mask,POLYS,i)

    def test_empty_trial_suppresses_no_events(self):
        trial=self.get(0)
        self.assertEqual(trial.frame(self.ref,False),'pending')
        self.assertEqual(trial.frame(self.test,False),'nuisance change during empty trial')
        self.assertEqual(trial.finish(),'nuisance change during empty trial')

    def test_pre_cue_and_missing(self):
        self.assertEqual(self.get(1).frame(self.test,False),'change before cue')
        self.assertEqual(self.get(2).finish(),'no response during target trial')
        self.assertEqual(self.get(0).finish(),'empty trial completed')

    def test_wrong_strip(self):
        self.assertEqual(self.get(2).frame(self.test,True),'first change outside requested strip')
        self.assertEqual(self.get(1).frame(self.test,True),'target strip responded')

    def test_map(self):
        with tempfile.TemporaryDirectory() as t:
            report=bench.labels(Path(t),POLYS,self.ref)
            self.assertTrue((Path(t)/'strip-map.png').exists())
            self.assertEqual(len(report),4)
            self.assertTrue(all(row['paired_fraction']>.99 for row in report))

    def test_camera_configuration(self):
        class MockCamera:
            sensor_modes=[dict(size=(4608,2592),fps=14.,bit_depth=10),dict(size=(1536,864),fps=120.13,bit_depth=10)]
            camera_controls={'AfMode':None,'NoiseReductionMode':None,'LensPosition':None}
            camera_properties={'Model':'imx708'}
            def create_video_configuration(self,**kwargs):return kwargs
            def configure(self,cfg):self.cfg=cfg
            def camera_configuration(self):return self.cfg
            def close(self):pass
        c=SimpleNamespace
        lib=c(controls=c(draft=c(NoiseReductionModeEnum=c(Off=0)),AfModeEnum=c(Manual=0)))
        with patch.dict('sys.modules',picamera2=c(Picamera2=MockCamera),libcamera=lib):
            cfg=dict(fps=120,exposure_us=1500,focus=.5,gain=2)
            cam=monitor.camera(cfg)
            self.assertEqual(cam.cfg['sensor']['output_size'],(1536,864))
            self.assertEqual(cam.cfg['controls']['FrameDurationLimits'],(8333,8333))
            self.assertFalse(cam.cfg['queue'])
            self.assertEqual(cam.cfg['main']['format'],'YUV420')
            cfg['sensor']['model']='different'
            with self.assertRaises(RuntimeError):monitor.camera(cfg)
            with self.assertRaises(RuntimeError):monitor.camera(dict(fps=200))
