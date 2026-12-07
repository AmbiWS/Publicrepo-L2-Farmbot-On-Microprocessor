"""Routine timing policy; all values are bounded Gaussian samples in seconds."""
import random
from hid_controller.humanizer import gauss_delay


class RoutineTiming:
    def __init__(self, rng=None, fatigue=None):
        self.rng = rng or random.Random()
        self.fatigue = fatigue

    def _duration(self, value):
        return value if self.fatigue is None else self.fatigue.duration(value)

    def key_hold(self):
        return min(5, self._duration(gauss_delay(.075, .02, .035, .135, rng=self.rng)))

    def after_zone(self):
        return self._duration(gauss_delay(.13, .04, .045, .220, rng=self.rng))/6

    def between_triggers(self):
        return self._duration(gauss_delay(.07, .018, .030, .110, rng=self.rng))

    def after_reset(self):
        # Reaction latency must not grow with a long-running session's fatigue.
        return gauss_delay(.010, .003, .005, .015, rng=self.rng)

    def zone_hold(self):
        return gauss_delay(.018, .004, .012, .025, rng=self.rng)

    def spam_period(self):
        # DOWN-to-DOWN cadence, shared by both profiles. Fatigue cannot turn
        # the 5 Hz lower bound into another long-session slowdown.
        return min(.2, self._duration(gauss_delay(.125, .02, .084, .2, rng=self.rng)))

    def auto_pulse_check(self):
        # Recovery interval stays bounded, regardless of session duration.
        return gauss_delay(3., .34, 2., 4., rng=self.rng)

    def spam_hold(self):
        return min(5, self._duration(gauss_delay(.012, .002, .008, .016, rng=self.rng)))
