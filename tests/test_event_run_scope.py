"""Run-scoped alerts; fake delivery only, no network or desktop input."""
import time
import unittest
from types import SimpleNamespace

from event_monitor.models import GameEvent
from event_monitor.service import EventService
from event_monitor.notifications import NotificationDispatcher


class RunScopeTests(unittest.TestCase):
    def make_service(self):
        self.sent, self.stopped, self.discarded = [], [], []
        service = EventService(notifier=SimpleNamespace(
            publish=self.sent.append, close=lambda timeout=0: None,
            discard_pending=lambda: self.discarded.append(True)), on_stop=self.stopped.append)
        self.addCleanup(service.close)
        return service

    def test_terminal_event_is_delivered_once_and_disarms_before_callback(self):
        service = self.make_service()
        events = [GameEvent(kind, kind, time.time(), stop) for kind, stop in
                  (("WHITE_CHAT", False), ("RESET", True), ("UNEXPECTED_WINDOW", True))]
        service.detector.observe = lambda *args, **kwargs: events
        service.set_running(True)
        service.on_stop = lambda event: self.stopped.append((event, service._run_requested))
        service.observe(None)
        service.observe(None)
        self.assertEqual(self.sent, [events[1]])
        self.assertEqual(self.stopped, [(events[1], False)])
        self.assertEqual(len(self.discarded), 1)

    def test_idle_and_old_generation_cannot_publish(self):
        service = self.make_service()
        event = GameEvent("RESET", "reset", time.time(), True)
        service.detector.observe = lambda *args, **kwargs: [event]
        service.observe(None)
        service.set_running(True)
        generation = service._generation
        service.set_running(False)
        service.observe(None, _generation=generation)
        self.assertFalse(self.sent or self.stopped)

    def test_stop_removes_queued_notifications(self):
        import queue
        dispatcher = object.__new__(NotificationDispatcher)
        dispatcher._queue = queue.Queue()
        dispatcher._queue.put(object())
        dispatcher._queue.put(object())
        dispatcher.discard_pending()
        self.assertTrue(dispatcher._queue.empty())
        self.assertEqual(dispatcher._queue.unfinished_tasks, 0)
