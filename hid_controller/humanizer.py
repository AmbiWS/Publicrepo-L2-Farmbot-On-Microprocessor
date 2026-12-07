"""Replaceable timing/path policies; these do not measure human likeness or stealth."""
from dataclasses import dataclass
import math
import random


def gauss_delay(mean, std, min_val, max_val, *, rng=None):
    if not all(math.isfinite(v) for v in (mean, std, min_val, max_val)) or not 0 <= min_val <= mean <= max_val or std < 0:
        raise ValueError("Expected finite 0 <= min <= mean <= max and std >= 0")
    if std == 0 or min_val == max_val:
        return mean
    rng = rng or random
    for _ in range(10000):
        value = rng.gauss(mean, std)
        if min_val <= value <= max_val:
            return value
    raise ValueError("Truncated normal has negligible probability inside the requested range")


def gaussian_point(bounds, *, rng=None):
    """Sample integer coordinates inside the existing, exclusive safe bounds."""
    left, top, right, bottom = bounds
    if right <= left or bottom <= top:
        raise ValueError("Point bounds must have positive area")
    return tuple(round(gauss_delay((low+high-1)/2, (high-low)/6,
                                  low, high-1, rng=rng))
                 for low, high in ((left, right), (top, bottom)))


def bezier_correction(dx, dy, *, rng=None, count=2):
    """Small cubic-Bezier increments, with exact sum and sub-count bend.

    Timing belongs to the caller so corrections can reuse an existing budget.
    """
    if count not in (1, 2):
        raise ValueError("A small correction needs one or two reports")
    length = math.hypot(dx, dy)
    if not length:
        return ((0, 0),)*count
    arc = gauss_delay(.2, .06, 0, .4, rng=rng)-.2
    nx, ny = -dy/length, dx/length
    p1 = (dx/3+nx*arc, dy/3+ny*arc)
    p2 = (2*dx/3+nx*arc, 2*dy/3+ny*arc)
    middle = (round(.375*p1[0]+.375*p2[0]+.125*dx),
              round(.375*p1[1]+.375*p2[1]+.125*dy))
    if count == 1:
        # A sub-report correction samples only the cubic's exact endpoint;
        # inserting an intermediate packet would add a USB interval.
        return ((dx, dy),)
    return (middle, (dx-middle[0], dy-middle[1]))


@dataclass
class HumanTiming:
    rng: object = None
    fatigue: object = None

    def _duration(self, value):
        return value if self.fatigue is None else self.fatigue.duration(value)

    def tap_duration(self, mean=.075):
        return min(5, self._duration(gauss_delay(mean, mean*.2, mean*.4, mean*1.8, rng=self.rng)))

    def click_duration(self):
        return self._duration(gauss_delay(.065, .012, .025, .12, rng=self.rng))

    def reaction_delay(self):
        return self._duration(gauss_delay(.14, .035, .04, .3, rng=self.rng))

    def tick(self):
        return gauss_delay(.010, .001, .008, .012, rng=self.rng)


@dataclass(frozen=True)
class MouseStep:
    dx: int
    dy: int
    delay: float


class BezierMousePath:
    def __init__(self, *, rng=None, timing=None, overshoot_probability=.25):
        if not 0 <= overshoot_probability <= 1:
            raise ValueError("overshoot_probability must be 0..1")
        self.rng = rng or random.Random()
        self.timing = timing or HumanTiming(self.rng)
        self.overshoot_probability = overshoot_probability

    def _segment(self, start, zone, speed_factor):
        x0, y0 = start
        x1, y1 = zone
        dx, dy = x1-x0, y1-y0
        distance = math.hypot(dx, dy)
        if not distance:
            return []
        arc = self.rng.gauss(0, distance*.10)
        nx, ny = -dy/distance, dx/distance
        p1 = (x0+dx/3+nx*arc, y0+dy/3+ny*arc)
        p2 = (x0+2*dx/3+nx*arc*.65, y0+2*dy/3+ny*arc*.65)
        duration = min(3.0, max(.08, (.08+.13*math.log2(1+distance/12))/speed_factor))
        count = max(1, math.ceil(duration/.010))
        acceleration = gauss_delay(2, .35, 1.3, 3, rng=self.rng)
        deceleration = gauss_delay(3.2, .4, 2.5, 4.2, rng=self.rng)
        steps, last = [], (x0, y0)
        for i in range(1, count+1):
            u = i/count
            t = u**acceleration/(u**acceleration+(1-u)**deceleration)
            a = 1-t
            point = (round(a**3*x0+3*a*a*t*p1[0]+3*a*t*t*p2[0]+t**3*x1),
                     round(a**3*y0+3*a*a*t*p1[1]+3*a*t*t*p2[1]+t**3*y1))
            steps.append(MouseStep(point[0]-last[0], point[1]-last[1], self.timing.tick()))
            last = point
        return steps

    def generate(self, start, zone, speed_factor=1.0):
        if not math.isfinite(speed_factor) or speed_factor <= 0:
            raise ValueError("speed_factor must be positive and finite")
        if any(type(v) is not int or abs(v) > 100000 for v in (*start, *zone)):
            raise ValueError("Path coordinates must be bounded integers")
        distance = math.dist(start, zone)
        if distance > 250 and self.rng.random() < self.overshoot_probability:
            amount = gauss_delay(5.5, 1.5, 3, 8, rng=self.rng)
            over = tuple(round(b+(b-a)*amount/distance) for a, b in zip(start, zone))
            return self._segment(start, over, speed_factor)+self._segment(over, zone, speed_factor)
        return self._segment(start, zone, speed_factor)
