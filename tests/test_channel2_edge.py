"""Bounded right-edge uncertainty must not hide meaningful Channel 2 loss."""
from dataclasses import replace
import unittest
import numpy as np
from event_monitor.engine import EventDetector
from vision.analyzer import FrameAnalyzer, GameState
from vision.config import VisionConfig


class Channel2EdgeTests(unittest.TestCase):
    def measurement(self, width, missing):
        image = np.zeros((12, width, 3), np.uint8)
        image[:, :width-missing] = (0, 255, 255)
        reading = FrameAnalyzer.measure_channel2(image, (15, 80, 60), (40, 255, 255))
        settings = VisionConfig().snapshot()
        state = GameState(None, None, reading.value, None, None, (), 0.,
                          config_revision=settings.revision, channel2_measurement=reading)
        return image, settings, state

    def test_three_pixel_edge_does_not_alert_on_start_or_after_confirmation(self):
        frame, settings, state = self.measurement(205, 3)
        self.assertAlmostEqual(state.channel2, 98.53658536585)
        detector = EventDetector()
        detector.set_running(True)
        for now in (0., .1, .4, 1., 301.):
            self.assertFalse(detector.observe(frame, state, settings, {}, 1, lane='channel2', now=now))
            self.assertEqual(detector.last_channel2_diagnostics['reason'], 'within_edge_tolerance')
        self.assertAlmostEqual(state.channel2, 98.53658536585)

    def test_larger_or_wide_bar_loss_still_notifies(self):
        for width, missing in ((205, 4), (205, 10), (1000, 15), (50, 3)):
            frame, settings, state = self.measurement(width, missing)
            detector = EventDetector()
            detector.set_running(True)
            events = detector.observe(frame, state, settings, {}, 1, lane='channel2', now=0.)
            self.assertEqual([e.kind for e in events], ['CHANNEL2_DROP'], (width, missing))
            self.assertFalse(events[0].stop)

    def test_stale_geometry_cannot_suppress_a_real_drop(self):
        frame, settings, state = self.measurement(205, 3)
        detector = EventDetector()
        detector.set_running(True)
        events = detector.observe(frame, replace(state, channel2=80), settings, {}, 1, lane='channel2', now=0.)
        self.assertEqual([e.kind for e in events], ['CHANNEL2_DROP'])

    def test_meaningful_drop_after_edge_noise_retains_temporal_confirmation(self):
        frame, settings, full = self.measurement(205, 3)
        _, _, low = self.measurement(205, 10)
        detector = EventDetector()
        detector.set_running(True)
        self.assertFalse(detector.observe(frame, full, settings, {}, 1, lane='channel2', now=0.))
        self.assertFalse(detector.observe(frame, low, settings, {}, 1, lane='channel2', now=1.))
        events = detector.observe(frame, low, settings, {}, 1, lane='channel2', now=1.3)
        self.assertEqual([e.kind for e in events], ['CHANNEL2_DROP'])
