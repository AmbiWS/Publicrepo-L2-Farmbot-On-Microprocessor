"""Weights select event TYPES, not frequency per second/minute."""
from dataclasses import dataclass
import math
import random
import time
import logging
from hid_controller.humanizer import gauss_delay
from .events import EventKind


@dataclass(frozen=True)
class EventWeights:
    camera: float = 55
    move: float = 37
    ground_click: float = 8

    def __post_init__(self):
        values = (self.camera, self.move, self.ground_click)
        if (not all(math.isfinite(v) and v >= 0 for v in values)
                or not math.isclose(sum(values), 100, abs_tol=1e-7)
                or not 40 <= self.camera <= 75 or not 3 <= self.ground_click <= 15):
            raise ValueError("Weights must total 100%; camera 40..75%, ground click 3..15%")


class EventSelector:
    def __init__(self, weights=None, *, rng=None, floating=True, clock=None):
        self.weights = weights or EventWeights()
        self.rng = rng or random.Random()
        self.floating = floating
        self.clock = clock or time.monotonic
        self.reset()

    def reset(self):
        """A new run starts at the configured baseline, not the previous sample."""
        self.current_weights = self.weights
        self.next_change = self.clock()+self.change_interval()
        return self.current_weights

    def change_interval(self):
        return gauss_delay(105, 40, 30, 180, rng=self.rng)

    def sample_weights(self):
        now = self.clock()
        if not self.floating or now < self.next_change:
            return self.current_weights
        previous = self.current_weights
        # Reverse at an edge instead of clipping: every change is exactly ±2/±1.
        camera = self.rng.choice([previous.camera+delta for delta in (-2, 2) if 40 <= previous.camera+delta <= 75])
        ground = self.rng.choice([previous.ground_click+delta for delta in (-1, 1) if 3 <= previous.ground_click+delta <= 15])
        self.current_weights = EventWeights(camera, 100-camera-ground, ground)
        self.next_change = now+self.change_interval()
        logging.getLogger(__name__).info("Mouse weights: camera=%s%% move=%s%% click=%s%%; next change in %.1fs",
                                         camera, 100-camera-ground, ground, self.next_change-now)
        return self.current_weights

    def choose(self):
        weights = self.sample_weights()
        return self.rng.choices((EventKind.CAMERA, EventKind.MOVE, EventKind.GROUND_CLICK),
                                weights=(weights.camera, weights.move, weights.ground_click), k=1)[0]

