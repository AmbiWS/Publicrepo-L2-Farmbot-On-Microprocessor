"""Shared, monotonic routine fatigue; no sleeping or input side effects."""
from dataclasses import dataclass
import threading
import time


@dataclass(frozen=True)
class FatigueState:
    steps: int
    duration_factor: float
    mouse_speed_factor: float


class Fatigue:
    INTERVAL = 15*60

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._started_at = None
        self._lock = threading.Lock()

    def reset(self):
        with self._lock:
            self._started_at = self._clock()

    def snapshot(self):
        with self._lock:
            elapsed = 0 if self._started_at is None else max(0, self._clock()-self._started_at)
        steps = int(elapsed//self.INTERVAL)
        # A subtle bounded drift: long sessions must never compound into
        # seconds of input latency or a near-zero cursor speed.
        effect = min(steps, 8)*.0025
        return FatigueState(steps, 1+effect, 1-effect)

    def duration(self, seconds):
        return seconds*self.snapshot().duration_factor

    def speed(self, value):
        return value*self.snapshot().mouse_speed_factor
