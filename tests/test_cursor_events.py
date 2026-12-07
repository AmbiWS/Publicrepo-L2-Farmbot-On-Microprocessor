"""Cursor event policies tested without real HID input."""
import random
import threading
import time
import unittest
from unittest.mock import patch
from hid_controller.protocol import InputPaused
from mouse_events.camera import CameraPlanner
from mouse_events.cursor import CursorHandler
from mouse_events.events import CursorMove
from mouse_events.micro import correction
from mouse_events.scheduler import MouseEventScheduler
from mouse_events.selector import EventSelector
from mouse_events.events import EventKind
from mouse_events.hot_test import HotTest
from vision.config import VisionConfig


class Controller:
    def __init__(self, position):
        self.position, self.calls = position, []

    def read_cursor(self):
        return self.position

    def move_to(self, x, y, **options):
        self.calls.append(((x, y), options))
        self.position = x, y


class CursorTests(unittest.TestCase):
    def test_hot_cursor_repeats_until_cancel_after_permission_without_camera(self):
        controller = Controller((50, 50))
        controller.enabled = False
        hot = HotTest(controller, VisionConfig(mouse_region=(10, 10, 100, 100)))
        self.addCleanup(hot.close)
        self.assertTrue(hot.arm_cursor())
        hot.start_if_hidden()
        self.assertEqual(len(controller.calls), 0)
        controller.enabled = True
        hot.start_if_hidden()
        end = time.monotonic()+3
        while len(controller.calls) < 3 and time.monotonic() < end:
            time.sleep(.005)
        self.assertGreaterEqual(len(controller.calls), 3)
        self.assertEqual(hot.state, "running")
        hot.cancel()
        hot.close()
        snapshot = len(controller.calls)
        hot.start_if_hidden()
        self.assertEqual(len(controller.calls), snapshot)
        self.assertEqual(hot.state, "cancelled")
        self.assertIsNone(hot.completed_counts)

    def test_hot_cursor_unconfigured_is_not_armed(self):
        hot = HotTest(Controller((0, 0)), VisionConfig())
        self.assertFalse(hot.arm_cursor())
        self.assertFalse(hot.active)

    def test_scheduler_executes_selected_move_then_camera_in_order(self):
        controller = Controller((50, 50))
        controller.enabled = True
        trace = []
        controller.set_enabled = lambda enabled: setattr(controller, "enabled", enabled)
        original_move = controller.move_to
        def move(*args, **kwargs):
            trace.append("move")
            original_move(*args, **kwargs)
        controller.move_to = move
        def camera(steps, **options):
            trace.append("camera")
            for step in steps:
                options["on_move"](step.dx, step.dy)
        controller.execute_mouse_steps = camera
        selector = EventSelector()
        choices = iter((EventKind.MOVE, EventKind.CAMERA))
        selector.choose = lambda: next(choices, EventKind.GROUND_CLICK)
        scheduler = MouseEventScheduler(controller, VisionConfig(camera_counts_per_360=1800, mouse_region=(10, 10, 100, 100)), selector)
        self.addCleanup(scheduler.close)
        scheduler.interval = lambda: .025
        scheduler.set_running(True)
        scheduler.set_enabled(True)
        end = time.monotonic()+2
        while len(trace) < 2 and time.monotonic() < end:
            time.sleep(.005)
        scheduler.set_enabled(False)
        self.assertEqual(trace, ["move", "camera"])
        self.assertIsNone(scheduler.error)

    def test_first_entry_from_far_and_later_zones_stay_inside(self):
        controller = Controller((900, 800))
        handler = CursorHandler(controller, VisionConfig(mouse_region=(20, 30, 100, 120)), random.Random(7))
        for _ in range(100):
            handler(CursorMove(), threading.Event())
        for (x, y), options in controller.calls:
            self.assertTrue(20 <= x < 100 and 30 <= y < 120)
            self.assertEqual(options["bounds"], (20, 30, 100, 120))
            self.assertEqual(options["jitter_radius"], 0)
            self.assertTrue(1.4 <= options["speed_factor"] <= 4.8)
        self.assertGreater(len(set(zone for zone, _ in controller.calls)), 70)

    def test_one_pass_only_at_edge_without_endpoint_feedback(self):
        controller = Controller((0, 0))
        handler = CursorHandler(controller, VisionConfig(mouse_region=(20, 30, 22, 32)), random.Random(7))
        handler(CursorMove(), threading.Event())
        self.assertEqual(len(controller.calls), 1)
        self.assertFalse(controller.calls[0][1]["endpoint_feedback"])
        self.assertTrue(all(20 <= p[0] < 22 and 30 <= p[1] < 32 for p, _ in controller.calls))

    def test_unconfigured_and_cancelled_do_not_move(self):
        controller = Controller((0, 0))
        handler = CursorHandler(controller, VisionConfig())
        handler(CursorMove(), threading.Event())
        handler.config.update(mouse_region=(0, 0, 100, 100))
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InputPaused):
            handler(CursorMove(), cancel)
        self.assertEqual(controller.calls, [])

    def test_correction_probability_range_and_size(self):
        rng = random.Random(75)
        values = [correction(rng, 100, 20) for _ in range(5000)]
        chosen = [v for v in values if v is not None]
        self.assertTrue(.05 <= len(chosen)/len(values) <= .25)
        self.assertTrue(all(-7 <= x <= -3 and y == 0 for x, y in chosen))

    def test_camera_nudge_is_optional_reverse_3_to_7_and_y_remains_bounded(self):
        planner = CameraPlanner(random.Random(75))
        changed = 0
        for _ in range(500):
            plan = planner.plan(1800, degrees=90, direction=1, micro=True)
            delta = sum(s.dx for s in plan.steps)-450
            self.assertTrue(delta == 0 or -7 <= delta <= -3)
            changed += delta != 0
            y = 0
            for step in plan.steps:
                y += step.dy
                self.assertLessEqual(abs(y), 60)
        self.assertTrue(25 <= changed <= 125)

