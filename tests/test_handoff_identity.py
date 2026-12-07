"""Reproduce replacement work arriving during a cancelled event's handoff."""
from contextlib import contextmanager
import threading
import unittest

from mouse_events.consumer import MouseEventConsumer
from mouse_events.coordinator import RoutineCoordinator
from mouse_events.events import CameraTurn, EventKind


class HandoffIdentityTests(unittest.TestCase):
    def test_replacement_cannot_enter_cancelled_items_window(self):
        started = threading.Event()
        class Controller:
            enabled = True
        class Window(RoutineCoordinator):
            switch = None
            @contextmanager
            def mouse_window(self, *args, **kwargs):
                with super().mouse_window(*args, **kwargs):
                    if self.switch is not None:
                        switch, self.switch = self.switch, None
                        switch()
                    yield
        coordinator = Window()
        consumer = MouseEventConsumer(Controller(), coordinator=coordinator,
            handlers={EventKind.CAMERA: lambda event, cancel: started.set()})
        first = consumer.submit(CameraTurn())
        second = []
        def replace_before_worker_starts():
            # The expired future is complete, but its window still has a budget.
            consumer.cancel_pending()
            second.append(consumer.submit(CameraTurn()))
            consumer.start()
            self.assertEqual(first.result(.5).status, "cancelled")
            self.assertFalse(started.wait(.05))
        coordinator.switch = replace_before_worker_starts
        try:
            self.assertEqual(consumer.run_one_at_safe_point().status, "cancelled")
            self.assertFalse(started.is_set())
            self.assertFalse(second[0].done())
            self.assertEqual(consumer.run_one_at_safe_point().status, "done")
            self.assertTrue(started.is_set())
            self.assertIsNone(consumer.error)
        finally:
            consumer.close()
