"""Cooperative arbitration. Routine must explicitly grant mouse a handoff window."""
from contextlib import contextmanager
import threading
import time
import math
from hid_controller.protocol import InputPaused


class RoutineCoordinator:
    def __init__(self):
        self._condition = threading.Condition()
        self._routine_active = False
        self._routine_waiting = 0
        self._mouse_active = False
        self._window = False
        self._budget = 0
        self._window_event = None

    @contextmanager
    def routine_action(self):
        """Protect an indivisible routine action from mouse interruption."""
        with self._condition:
            self._routine_waiting += 1
            try:
                while self._mouse_active or self._routine_active or self._window:
                    self._condition.wait(.05)
                self._routine_active = True
            finally:
                self._routine_waiting -= 1
        try:
            yield
        finally:
            with self._condition:
                self._routine_active = False
                self._condition.notify_all()

    @contextmanager
    def mouse_window(self, max_events=1, release_timeout=.75, *, event_id=None):
        if type(max_events) is not int or max_events < 1:
            raise ValueError("max_events must be positive")
        if not math.isfinite(release_timeout) or release_timeout <= 0:
            raise ValueError("Release timeout must be positive and finite")
        with self._condition:
            if self._routine_active or self._window:
                raise RuntimeError("Mouse window must be opened between primary actions")
            self._window, self._budget = True, max_events
            self._window_event = event_id
            self._condition.notify_all()
        try:
            yield
        finally:
            with self._condition:
                self._window = False
                self._window_event = None
                deadline = time.monotonic()+release_timeout
                while self._mouse_active:
                    remaining = deadline-time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Mouse action did not release the handoff")
                    self._condition.wait(min(.01, remaining))
                self._condition.notify_all()

    @contextmanager
    def mouse_action(self, cancelled, *, event_id=None):
        with self._condition:
            while not (self._window and self._budget > 0 and not self._routine_active and not self._mouse_active
                       and (self._window_event is None or self._window_event == event_id)):
                if cancelled.is_set():
                    raise InputPaused("Mouse event cancelled before handoff")
                self._condition.wait(.025)
            if cancelled.is_set():
                raise InputPaused("Mouse event cancelled")
            self._budget -= 1
            self._mouse_active = True
        try:
            yield
        finally:
            with self._condition:
                self._mouse_active = False
                self._condition.notify_all()
