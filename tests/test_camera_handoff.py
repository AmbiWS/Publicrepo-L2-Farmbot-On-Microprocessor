"""Complete calibrated drags within the existing routine handoff budget."""
import random
import threading
import unittest
from unittest.mock import patch
from hid_controller.protocol import InputPaused
from mouse_events.camera import CameraHandler, CameraPlanner
from mouse_events.events import CameraTurn
from mouse_events.scheduler import MouseEventScheduler
from mouse_events.selector import EventSelector
from tests.test_camera import Controller
from vision.config import VisionConfig


class CameraHandoffTests(unittest.TestCase):
    def test_full_angle_and_curve_fit_existing_window_at_portable_calibrations(self):
        for calibration in (1800, 3600):
            for seed in range(100):
                plan = CameraPlanner(random.Random(seed)).plan(calibration, handoff=True)
                self.assertTrue(25 <= plan.degrees <= 150)
                self.assertEqual(sum(s.dx for s in plan.steps),
                                 plan.direction*round(calibration*plan.degrees/360))
                self.assertTrue(7 <= len(plan.steps) <= 8)
                self.assertLessEqual(sum(s.delay for s in plan.steps), .096)
                self.assertTrue(all(.008 <= s.delay <= .012 for s in plan.steps))
                y = 0
                for step in plan.steps:
                    y += step.dy
                    self.assertLessEqual(abs(y), 60)
                self.assertEqual(y, plan.end_offset)
                self.assertGreater(len({s.dx for s in plan.steps}), 3)

    def test_large_calibration_never_breaks_hid_limits_to_force_completion(self):
        for seed in range(100):
            plan = CameraPlanner(random.Random(seed)).plan(100000, handoff=True)
            self.assertTrue(all(abs(s.dx) <= 2047 and abs(s.dy) <= 2047 for s in plan.steps))

    def test_old_curve_is_cut_by_120ms_window_but_new_curve_completes(self):
        class BudgetController(Controller):
            def execute_mouse_steps(self, steps, cancel=None, on_move=None):
                # Include scheduling/button overhead inside the same 120 ms.
                self.elapsed, self.sent = .016, 0
                for step in steps:
                    self.elapsed += step.delay
                    if self.elapsed >= .12 or cancel.is_set():
                        raise InputPaused("routine priority")
                    self.sent += step.dx
                    on_move(step.dx, step.dy)
        config = VisionConfig(camera_counts_per_360=1800)
        old = BudgetController()
        handler = CameraHandler(old, config, CameraPlanner(random.Random(2)))
        with self.assertRaises(InputPaused):
            handler(CameraTurn(), threading.Event())
        self.assertLess(abs(old.sent), abs(sum(s.dx for s in handler.last_plan.steps)))
        new = BudgetController()
        handler = CameraHandler(new, config, CameraPlanner(random.Random(2)), handoff=lambda: True)
        handler(CameraTurn(), threading.Event())
        self.assertEqual(new.sent, sum(s.dx for s in handler.last_plan.steps))
        self.assertLess(new.elapsed, .12)

    def test_handoff_does_not_override_urgent_cancel_or_lose_partial_offset(self):
        controller = Controller()
        controller.partial = 2
        handler = CameraHandler(controller, VisionConfig(camera_counts_per_360=1800),
                                CameraPlanner(random.Random(4)), handoff=lambda: True)
        with self.assertRaises(InputPaused):
            handler(CameraTurn(), threading.Event())
        self.assertEqual(handler.offset, sum(s.dy for s in controller.calls[0][:2]))
        cancel = threading.Event()
        cancel.set()
        before = handler.offset
        controller.partial = None
        with self.assertRaises(InputPaused):
            handler(CameraTurn(), cancel)
        self.assertEqual(handler.offset, before)

    def test_scheduler_selects_compact_curve_only_with_routine(self):
        controller = Controller()
        scheduler = MouseEventScheduler(controller, VisionConfig(camera_counts_per_360=1800), EventSelector())
        try:
            with patch.object(scheduler.handler.planner, "plan", wraps=scheduler.handler.planner.plan) as planned:
                scheduler.handler(CameraTurn(), threading.Event())
                self.assertNotIn("handoff", planned.call_args.kwargs)
                scheduler.routine_present = True
                scheduler.handler(CameraTurn(), threading.Event())
                self.assertTrue(planned.call_args.kwargs["handoff"])
        finally:
            scheduler.close()
