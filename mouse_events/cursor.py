"""Single-pass movement within the configured screen region."""
import random
from hid_controller.humanizer import BezierMousePath, gauss_delay, gaussian_point
from hid_controller.protocol import InputPaused


class CursorHandler:
    def __init__(self, controller, config, rng=None, *, fatigue=None):
        self.controller, self.config = controller, config
        self.rng = rng or random.Random()
        self.fatigue = fatigue
        self.path = BezierMousePath(rng=self.rng, overshoot_probability=0)
        self.last_zone = None

    def __call__(self, event, cancel):
        region = self.config.snapshot().mouse_region
        return self.move_in_region(region, cancel)

    def move_in_region(self, region, cancel):
        if region is None:
            return  # Not configured yet: retain the other event's probability.
        if cancel.is_set():
            raise InputPaused("Cursor event cancelled")
        left, top, right, bottom = region
        start = self.controller.read_cursor()
        zone = gaussian_point(region, rng=self.rng)
        if zone == start and (right-left)*(bottom-top) > 1:
            zone = (left if start[0] != left else right-1, top if start[1] != top else bottom-1)
        self.last_zone = zone
        speed = 2*gauss_delay(1.4, .35, .7, 2.4, rng=self.rng)
        if self.fatigue is not None:
            speed = self.fatigue.speed(speed)
        self.controller.move_to(*zone, speed_factor=speed, jitter_radius=0, bounds=region, cancel=cancel,
                                path=self.path, endpoint_feedback=False)
