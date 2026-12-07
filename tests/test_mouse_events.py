import random
import threading
import time
import unittest

from mouse_events import CameraTurn, EventKind, EventSelector, EventWeights, RoutineCoordinator, MouseEventConsumer
from hid_controller.protocol import InputPaused


class Controller:
    enabled = True

    def __init__(self):
        self.calls = []

    def camera_drag(self, dx, dy, **kwargs):
        self.calls.append((dx, dy))

    def set_enabled(self, enabled):
        self.enabled = enabled


class MouseEventTests(unittest.TestCase):
    def make_consumer(self, controller=None, **kwargs):
        controller = controller or Controller()
        kwargs.setdefault("handlers", {EventKind.CAMERA: lambda event, cancel: controller.camera_drag(event.label, 0, cancel=cancel)})
        consumer = MouseEventConsumer(controller, **kwargs)
        consumer.start()
        self.addCleanup(consumer.close)
        return consumer

    def test_fifo_requires_explicit_handoff_and_one_event_budget(self):
        controller = Controller()
        consumer = self.make_consumer(controller)
        first = consumer.submit(CameraTurn("10"))
        second = consumer.submit(CameraTurn("-20"))
        time.sleep(.06)
        self.assertFalse(controller.calls)
        with consumer.coordinator.routine_action():
            time.sleep(.03)
            self.assertFalse(controller.calls)
        result = consumer.run_one_at_safe_point()
        self.assertEqual(result.status, "done")
        self.assertTrue(first.done())
        self.assertFalse(second.done())
        self.assertEqual(controller.calls, [("10", 0)])
        consumer.run_one_at_safe_point()
        self.assertEqual(controller.calls, [("10", 0), ("-20", 0)])
        self.assertEqual(consumer.pending, 0)

    def test_cancellation_discards_queue_instead_of_replaying_on_resume(self):
        consumer = self.make_consumer()
        futures = [consumer.submit(CameraTurn(str(dx))) for dx in (10, 20, 30)]
        time.sleep(.03)
        consumer.cancel_pending()
        for future in futures:
            self.assertEqual(future.result(2).status, "cancelled")
        self.assertEqual(consumer.pending, 0)
        self.assertFalse(consumer.controller.calls)

    def test_close_cancels_active_handler_and_releases_handoff(self):
        entered = threading.Event()

        class BlockingController(Controller):
            def camera_drag(self, dx, dy, cancel=None, **kwargs):
                entered.set()
                if not cancel.wait(2):
                    raise RuntimeError("test handler not cancelled")
                raise InputPaused("cancelled")

        consumer = self.make_consumer(BlockingController())
        future = consumer.submit(CameraTurn("10"))
        with consumer.coordinator.mouse_window():
            self.assertTrue(entered.wait(2))
            consumer.close()
        self.assertEqual(future.result(1).status, "cancelled")

    def test_routine_waits_for_mouse_cleanup_before_continuing(self):
        entered, release, routine_entered = (threading.Event() for _ in range(3))

        class SlowController(Controller):
            def camera_drag(self, *args, **kwargs):
                entered.set()
                self.assert_release = release.wait(2)

        consumer = self.make_consumer(SlowController())
        future = consumer.submit(CameraTurn("10"))

        def routine():
            with consumer.coordinator.routine_action():
                routine_entered.set()

        with consumer.coordinator.mouse_window():
            self.assertTrue(entered.wait(2))
            thread = threading.Thread(target=routine)
            thread.start()
            self.assertFalse(routine_entered.wait(.03))
            release.set()
            self.assertEqual(future.result(2).status, "done")
        thread.join(2)
        self.assertTrue(routine_entered.is_set())

    def test_weight_bounds_and_sampling(self):
        now = [0.0]
        selector = EventSelector(rng=random.Random(3), clock=lambda: now[0])
        for _ in range(1000):
            previous = selector.current_weights
            self.assertTrue(30 <= selector.next_change-now[0] <= 180)
            now[0] = selector.next_change
            weights = selector.sample_weights()
            self.assertTrue(40 <= weights.camera <= 75)
            self.assertTrue(3 <= weights.ground_click <= 15)
            self.assertEqual(abs(weights.camera-previous.camera), 2)
            self.assertEqual(abs(weights.ground_click-previous.ground_click), 1)
            self.assertAlmostEqual(weights.camera+weights.move+weights.ground_click, 100)
        selector = EventSelector(rng=random.Random(4), floating=False)
        counts = {kind: 0 for kind in EventKind}
        for _ in range(10000):
            counts[selector.choose()] += 1
        for kind, expected in zip(EventKind, (.55, .37, .08)):
            self.assertLess(abs(counts[kind]/10000-expected), .02)
        with self.assertRaises(ValueError):
            EventWeights(76, 10, 14)
        with self.assertRaises(ValueError):
            EventWeights(50, 24, 26)

    def test_each_run_resets_to_exact_baseline(self):
        now = [0.0]
        selector = EventSelector(rng=random.Random(12), clock=lambda: now[0])
        self.assertEqual(selector.sample_weights(), EventWeights(55, 37, 8))
        now[0] = selector.next_change
        changed = selector.sample_weights()
        self.assertNotEqual(changed, EventWeights())
        self.assertEqual(selector.current_weights, changed)
        selector.reset()
        self.assertEqual(selector.current_weights, EventWeights())
        self.assertEqual(selector.sample_weights(), EventWeights())

    def test_weight_timer_keeps_weights_between_changes_and_does_not_catch_up(self):
        now = [0.0]
        selector = EventSelector(rng=random.Random(7), clock=lambda: now[0])
        deadline = selector.next_change
        for _ in range(100):
            selector.choose()
            self.assertEqual(selector.current_weights, EventWeights())
        now[0] = deadline-.001
        self.assertEqual(selector.sample_weights(), EventWeights())
        now[0] = deadline
        changed = selector.sample_weights()
        self.assertEqual(abs(changed.camera-55), 2)
        self.assertEqual(selector.sample_weights(), changed)
        now[0] += 10000
        updated = selector.sample_weights()
        self.assertEqual(abs(updated.camera-changed.camera), 2)
        self.assertTrue(30 <= selector.next_change-now[0] <= 180)

    def test_weight_edges_reverse_without_clipping_the_step(self):
        for weights in (EventWeights(40, 57, 3), EventWeights(75, 10, 15)):
            now = [0.0]
            selector = EventSelector(weights, clock=lambda: now[0])
            now[0] = selector.next_change
            changed = selector.sample_weights()
            self.assertEqual(abs(changed.camera-weights.camera), 2)
            self.assertEqual(abs(changed.ground_click-weights.ground_click), 1)

    def test_camera_handler_is_deliberately_unimplemented(self):
        consumer = MouseEventConsumer(Controller())
        self.addCleanup(consumer.close)
        with self.assertRaises(NotImplementedError):
            consumer.submit(CameraTurn())
        self.assertEqual(consumer.pending, 0)

    def test_queue_backpressure(self):
        consumer = MouseEventConsumer(Controller(), max_queue=1, handlers={EventKind.CAMERA: lambda event, cancel: None})
        self.addCleanup(consumer.close)
        consumer.submit(CameraTurn("first"))
        import queue
        with self.assertRaises(queue.Full):
            consumer.submit(CameraTurn("second"))

    def test_handoff_release_has_a_deadline_without_permitting_overlapping_routine_input(self):
        consumer=self.make_consumer()
        entered,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        def stalled(event,cancel):
            entered.set()
            release.wait(2)
        consumer.handlers[EventKind.CAMERA]=stalled
        future=consumer.submit(CameraTurn())
        started=time.monotonic()
        try:
            with self.assertRaisesRegex(TimeoutError,'did not release'):
                with consumer.coordinator.mouse_window(release_timeout=.03):
                    self.assertTrue(entered.wait(1))
            self.assertTrue(consumer.coordinator._mouse_active)
            self.assertFalse(consumer.coordinator._routine_active)
            self.assertLess(time.monotonic()-started,.5)
        finally:
            release.set()
        self.assertEqual(future.result(1).status,'done')
