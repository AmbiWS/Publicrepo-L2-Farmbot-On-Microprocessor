"""Small occasional correction shared by cursor and camera policies."""
import math
from hid_controller.humanizer import gauss_delay


def correction(rng, dx, dy):
    probability = gauss_delay(.15, .05, .05, .25, rng=rng)
    if rng.random() >= probability:
        return None
    length = math.hypot(dx, dy)
    if not length:
        return None
    amount = round(gauss_delay(5, .8, 3, 7, rng=rng))
    # Reverse the dominant axis: a definite 3..7 unit correction, not drift.
    if abs(dx) >= abs(dy):
        return (-amount if dx > 0 else amount, 0)
    return (0, -amount if dy > 0 else amount)
