"""Click event tests use a fake controller and never send desktop input."""
import random
import threading
import time
import unittest
from unittest.mock import patch
from hid_controller.protocol import InputPaused
from mouse_events.events import GroundClick, EventKind
from mouse_events.ground_click import GroundClickHandler
from mouse_events.scheduler import MouseEventScheduler
from mouse_events.selector import EventSelector
from mouse_events.hot_test import HotTest
from mouse_events.consumer import MouseEventConsumer
from vision.config import VisionConfig


class Controller:
    enabled = True

    def __init__(self):
        self.position = (800, 700)
        self.calls = []
        self.cancel_on_move = False

    def read_cursor(self):
        return self.position

    def move_to(self, x, y, **kwargs):
        self.position = (x, y)
        self.calls.append(("move", (x, y), kwargs))
        if self.cancel_on_move:
            kwargs["cancel"].set()

    def click(self, button, **kwargs):
        self.calls.append(("click", button, kwargs))
        return True

    def set_enabled(self, enabled):
        self.enabled = enabled


class GroundClickTests(unittest.TestCase):
    def test_start_scheduler_runs_all_three_selected_events_in_order(self):
        controller = Controller()
        def camera(steps, **options):
            controller.calls.append(("camera", None, {}))
            for step in steps:
                options["on_move"](step.dx, step.dy)
        controller.execute_mouse_steps = camera
        selector = EventSelector()
        choices = iter((EventKind.CAMERA, EventKind.MOVE, EventKind.GROUND_CLICK))
        selector.choose = lambda: next(choices, EventKind.MOVE)
        config = VisionConfig(camera_counts_per_360=1800, mouse_region=(10, 10, 100, 100), click_region=(200, 200, 300, 300))
        scheduler = MouseEventScheduler(controller, config, selector)
        self.addCleanup(scheduler.close)
        scheduler.interval = lambda: .025
        scheduler.set_running(True)
        self.assertEqual(selector.current_weights.camera, 55)
        scheduler.set_enabled(True)
        end = time.monotonic()+2
        while len(controller.calls) < 4 and time.monotonic() < end:
            time.sleep(.005)
        scheduler.set_enabled(False)
        self.assertEqual([call[0] for call in controller.calls], ["camera", "move", "move", "click"])
        self.assertIsNone(scheduler.error)

    def test_hot_click_repeats_until_cancel_and_waits_for_permission(self):
        controller = Controller()
        controller.enabled = False
        hot = HotTest(controller, VisionConfig(click_region=(10, 10, 100, 100)))
        self.addCleanup(hot.close)
        self.assertTrue(hot.arm_click())
        hot.start_if_hidden()
        self.assertEqual(controller.calls, [])
        controller.enabled = True
        hot.start_if_hidden()
        end = time.monotonic()+7
        while len(controller.calls) < 6 and time.monotonic() < end:
            time.sleep(.005)
        self.assertEqual([call[0] for call in controller.calls[:6]], ["move", "click"]*3)
        self.assertEqual(hot.state, "running")
        hot.cancel()
        hot.close()
        count = len(controller.calls)
        time.sleep(.05)
        self.assertEqual(len(controller.calls), count)
        self.assertEqual(hot.state, "cancelled")

    def test_hot_click_requires_its_own_region(self):
        hot = HotTest(Controller(), VisionConfig(mouse_region=(0, 0, 50, 50)))
        self.assertFalse(hot.arm_click())
        self.assertFalse(hot.active)

    def test_move_then_one_left_click_in_separate_region(self):
        controller = Controller()
        config = VisionConfig(mouse_region=(0, 0, 20, 20), click_region=(100, 100, 200, 200))
        handler = GroundClickHandler(controller, config, random.Random(4))
        handler(GroundClick(), threading.Event())
        self.assertEqual([call[0] for call in controller.calls], ["move", "click"])
        _, (x, y), options = controller.calls[0]
        self.assertTrue(100 <= x < 200 and 100 <= y < 200)
        self.assertTrue(1.4 <= options["speed_factor"] <= 4.8)
        self.assertFalse(options["endpoint_feedback"])
        self.assertEqual(controller.calls[1][1], "left")
        self.assertEqual(controller.calls[1][2]["bounds"], config.snapshot().click_region)
        self.assertTrue(.2 <= handler.last_pause <= 2)

    def test_pause_blocks_cooperating_keyboard_and_next_mouse_event(self):
        controller = Controller()
        handler = GroundClickHandler(controller, VisionConfig(click_region=(10, 10, 100, 100)))
        clicked = threading.Event()
        entered_routine = threading.Event()
        original_click = controller.click
        def click(*args, **kwargs):
            result = original_click(*args, **kwargs)
            clicked.set()
            return result
        controller.click = click
        consumer = MouseEventConsumer(controller, handlers={EventKind.GROUND_CLICK: handler})
        consumer.start()
        self.addCleanup(consumer.close)
        first = consumer.submit(GroundClick())
        second = consumer.submit(GroundClick())
        def routine():
            with consumer.coordinator.routine_action():
                entered_routine.set()
        with patch("mouse_events.ground_click.gauss_delay", return_value=.2):
            runner = threading.Thread(target=lambda: consumer.run_one_at_safe_point(timeout=2))
            runner.start()
            self.assertTrue(clicked.wait(1))
            routine_thread = threading.Thread(target=routine)
            routine_thread.start()
            try:
                self.assertFalse(entered_routine.wait(.05))
                self.assertFalse(first.done())
                self.assertFalse(second.done())
                self.assertEqual(len(controller.calls), 2)
            finally:
                runner.join(2)
                routine_thread.join(2)
        self.assertTrue(entered_routine.is_set())
        self.assertEqual(first.result().status, "done")
        self.assertFalse(second.done())

    def test_pause_is_immediately_cancellable(self):
        controller = Controller()
        cancel = threading.Event()
        original_click = controller.click
        def click(*args, **kwargs):
            result = original_click(*args, **kwargs)
            cancel.set()
            return result
        controller.click = click
        handler = GroundClickHandler(controller, VisionConfig(click_region=(10, 10, 100, 100)))
        start = time.monotonic()
        with self.assertRaises(InputPaused):
            handler(GroundClick(), cancel)
        self.assertLess(time.monotonic()-start, .1)

    def test_cancel_between_movement_and_click_prevents_click(self):
        controller = Controller()
        controller.cancel_on_move = True
        handler = GroundClickHandler(controller, VisionConfig(click_region=(10, 10, 100, 100)))
        with self.assertRaises(InputPaused):
            handler(GroundClick(), threading.Event())
        self.assertEqual([call[0] for call in controller.calls], ["move"])

    def test_unconfigured_area_is_skipped(self):
        controller = Controller()
        GroundClickHandler(controller, VisionConfig())(GroundClick(), threading.Event())
        self.assertEqual(controller.calls, [])

    def test_scheduler_dispatches_ground_click(self):
        controller = Controller()
        selector = EventSelector()
        choices = iter((EventKind.GROUND_CLICK,))
        selector.choose = lambda: next(choices, EventKind.MOVE)
        scheduler = MouseEventScheduler(controller, VisionConfig(click_region=(10, 10, 100, 100)), selector)
        self.addCleanup(scheduler.close)
        scheduler.interval = lambda: .025
        scheduler.set_running(True)
        scheduler.set_enabled(True)
        end = time.monotonic()+2
        while len(controller.calls) < 2 and time.monotonic() < end:
            time.sleep(.005)
        scheduler.set_enabled(False)
        self.assertEqual([call[0] for call in controller.calls], ["move", "click"])
        self.assertIsNone(scheduler.error)
