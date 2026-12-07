"""Independent random sequence mode selection every 3..7 active minutes."""
from runtime_strings import PROFILE_FAST, PROFILE_PRECISE
import logging
import random
import time
from hid_controller.humanizer import gauss_delay


class SequenceModes:
    def __init__(self, rng=None, clock=None):
        self.rng = rng or random.Random()
        self.clock = clock or time.monotonic
        self.reset()

    def interval(self):
        return gauss_delay(300, 55, 180, 420, rng=self.rng)

    def reset(self):
        self._forced_fast = False
        self.mode = PROFILE_PRECISE
        self.next_change = self.clock()+self.interval()

    @property
    def label(self):
        return "Fast" if self.mode == PROFILE_FAST else "Precise"

    def update(self, now, *, force_fast=False):
        if force_fast:
            self._forced_fast = True
            self.mode = PROFILE_FAST
            return self.mode
        if self._forced_fast:
            self._forced_fast = False
            self.mode = PROFILE_PRECISE
            self.next_change = now+self.interval()
        if now >= self.next_change:
            self.mode = self.rng.choice((PROFILE_PRECISE, PROFILE_FAST))
            self.next_change = now+self.interval()
            logging.getLogger("display.triggers").info("Trigger mode: %s; next selection in %.1fs", self.label, self.next_change-now)
        return self.mode
