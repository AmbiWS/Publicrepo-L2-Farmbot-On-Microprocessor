"""One optional lateral step after a successful selection, before primary input."""
import random
from hid_controller.humanizer import gauss_delay


class EntryStep:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.pending = False

    def arm(self):
        self.pending = True

    def reset(self):
        self.pending = False

    def plan(self, enabled=True):
        if not self.pending:
            return None
        self.pending = False
        if not enabled:
            return None
        probability = self.rng.uniform(.25, .33)
        if self.rng.random() >= probability:
            return None
        return self.rng.choice(("A", "D")), gauss_delay(.25, .017, .2, .3, rng=self.rng), probability
