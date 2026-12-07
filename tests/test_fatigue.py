"""Virtual-clock fatigue tests: no 15-minute waits or real input."""
import random
import unittest
from types import SimpleNamespace
from hid_controller.fatigue import Fatigue
from hid_controller.humanizer import HumanTiming
from routine.timing import RoutineTiming
from mouse_events.camera import CameraPlanner
from mouse_events.ground_click import GroundClickHandler
from mouse_events.scheduler import MouseEventScheduler
from mouse_events.selector import EventSelector
from vision.config import VisionConfig


class FatigueTests(unittest.TestCase):
    def profile(self):
        now = [100.0]
        profile = Fatigue(clock=lambda: now[0])
        profile.reset()
        return now, profile

    def test_exact_quarter_hour_boundaries_bounded_drift_and_reset(self):
        now, profile = self.profile()
        for elapsed, steps in ((0, 0), (899.999, 0), (900, 1), (1799.999, 1), (1800, 2), (3600, 4), (7200, 8), (86400, 96), (10**12, int(10**12//900))):
            now[0] = 100+elapsed
            snapshot = profile.snapshot()
            self.assertEqual(snapshot.steps, steps)
            self.assertAlmostEqual(snapshot.duration_factor, 1+min(steps, 8)*.0025)
            self.assertAlmostEqual(snapshot.mouse_speed_factor, 1-min(steps, 8)*.0025)
        profile.reset()
        self.assertEqual(profile.snapshot().steps, 0)
        self.assertEqual(Fatigue(clock=lambda: 100000).snapshot().duration_factor, 1)

    def test_keyboard_and_click_delays_scale_but_report_tick_does_not(self):
        now, profile = self.profile()
        now[0] += 3600
        baseline, tired = RoutineTiming(random.Random(8)), RoutineTiming(random.Random(8), profile)
        for name in ("key_hold", "after_zone", "between_triggers", "spam_period", "spam_hold"):
            self.assertAlmostEqual(getattr(tired, name)()/getattr(baseline, name)(), 1.01)
        baseline, tired = HumanTiming(random.Random(9)), HumanTiming(random.Random(9), profile)
        for name in ("tap_duration", "click_duration", "reaction_delay"):
            self.assertAlmostEqual(getattr(tired, name)()/getattr(baseline, name)(), 1.01)
        self.assertEqual(baseline.tick(), tired.tick())

    def test_reaction_zone_hold_and_recovery_interval_do_not_grow_with_fatigue(self):
        now, profile = self.profile()
        now[0] += 3*3600
        baseline, tired = RoutineTiming(random.Random(8)), RoutineTiming(random.Random(8), profile)
        for name in ("after_reset", "zone_hold", "auto_pulse_check"):
            self.assertEqual(getattr(tired, name)(), getattr(baseline, name)())

    def test_cursor_and_click_pause_share_profile_without_double_slowing(self):
        now, profile = self.profile()
        now[0] += 1800
        config = VisionConfig(mouse_region=(10, 10, 100, 100), click_region=(10, 10, 100, 100))
        speeds, pauses = [], []
        for fatigue in (None, profile):
            moves = []
            controller = SimpleNamespace(read_cursor=lambda: (20, 20),
                                         move_to=lambda *args, **kwargs: moves.append(kwargs),
                                         click=lambda *args, **kwargs: True)
            handler = GroundClickHandler(controller, config, random.Random(8), fatigue=fatigue)
            cancel = SimpleNamespace(is_set=lambda: False, wait=lambda delay: False)
            handler(None, cancel)
            speeds.append(moves[0]["speed_factor"])
            pauses.append(handler.last_pause)
        self.assertAlmostEqual(speeds[1]/speeds[0], .995)
        self.assertAlmostEqual(pauses[1]/pauses[0], 1.005)

    def test_camera_slower_but_angle_y_bounds_and_report_limits_unchanged(self):
        fast = CameraPlanner(random.Random(8)).plan(1800, degrees=90, direction=1, duration=.5)
        tired = CameraPlanner(random.Random(8)).plan(1800, degrees=90, direction=1, duration=.5, speed_factor=.99)
        self.assertGreater(len(tired.steps), len(fast.steps))
        self.assertEqual(sum(s.dx for s in tired.steps), sum(s.dx for s in fast.steps))
        self.assertEqual(tired.end_offset, fast.end_offset)
        self.assertTrue(all(.008 <= s.delay <= .012 for s in tired.steps))

    def test_only_new_start_resets_shared_clock_not_home_permission(self):
        now, profile = self.profile()
        controller = SimpleNamespace(enabled=False, fatigue=profile, read_cursor=lambda: (20, 20))
        scheduler = MouseEventScheduler(controller, VisionConfig(), EventSelector(), rng=random.Random(8))
        self.addCleanup(scheduler.close)
        self.assertIs(scheduler.handler.fatigue, profile)
        self.assertIs(scheduler.cursor_handler.fatigue, profile)
        self.assertIs(scheduler.click_handler.fatigue, profile)
        scheduler.set_running(True)
        now[0] += 1800
        scheduler.set_enabled(False)
        scheduler.set_enabled(True)
        scheduler.set_running(True)
        self.assertEqual(profile.snapshot().steps, 2)
        scheduler.set_running(False)
        scheduler.set_running(True)
        self.assertEqual(profile.snapshot().steps, 0)

