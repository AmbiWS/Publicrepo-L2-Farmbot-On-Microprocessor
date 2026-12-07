import unittest
import numpy as np
from vision.regions import compact_regions, RegionFrame
from vision.capture_process import IsolatedScreenCapturer
from vision.config import VisionConfig
from vision.analyzer import FrameAnalyzer


class RegionBackend:
    epoch=1
    last_error=None
    def __init__(self): self.calls=0
    def grab_region(self,rect):
        self.calls+=1
        if self.calls>1: return None
        l,t,r,b=rect
        return np.full((b-t,r-l,3),(0,0,180),np.uint8)
    def release(self): pass


class RegionTests(unittest.TestCase):
    def test_distant_rois_are_not_joined_and_analysis_matches_dense(self):
        regions=((10,10,110,20),(1000,800,1100,810))
        self.assertEqual(compact_regions(regions),regions)
        capture=IsolatedScreenCapturer(factory=RegionBackend,startup_timeout=5)
        self.addCleanup(capture.release)
        frame=capture.grab_regions(regions)
        self.assertIsInstance(frame,RegionFrame,capture.last_error)
        self.assertEqual(sum(p.nbytes for _,p in frame.tiles),6000)
        config=VisionConfig()
        config.update(rois={'channel1':regions[0],'zone_channel1':regions[1]})
        a=FrameAnalyzer()
        sparse=a.analyze_state(frame,config.snapshot(),timestamp=1)
        dense=a.analyze_state(frame.copy(),config.snapshot(),offset=(10,10),timestamp=1)
        self.assertEqual(sparse,dense)
        self.assertGreater(capture.epoch,0)
        epoch=capture.epoch
        self.assertIsNone(capture.grab_regions(regions))
        self.assertEqual(capture.epoch,epoch)
        self.assertIsNone(capture.last_error)
    def test_overlapping_rois_are_wholly_contained_in_merged_tile(self):
        self.assertEqual(compact_regions(((0,0,100,20),(50,0,150,20))),((0,0,150,20),))
