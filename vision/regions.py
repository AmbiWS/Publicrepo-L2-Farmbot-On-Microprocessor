"""Sparse ROI transport from one duplication observation, never mixed frames."""
from dataclasses import dataclass
import numpy as np
from .config import validate_region

ROI_MARGIN = 5


def search_rect(rect, frame, offset=(0, 0), margin=ROI_MARGIN):
    if rect is None:
        return None
    l, t, r, b = rect
    if isinstance(frame, RegionFrame):
        # Sparse capture tiles already define the available pixel boundary.
        return rect
    return (max(offset[0], l-margin), max(offset[1], t-margin),
            min(offset[0]+frame.shape[1], r+margin), min(offset[1]+frame.shape[0], b+margin))


class LocalROIAligner:
    """Use calibrated pixels first; local recovery requires an explicit validator.

    Zero CHANNEL1/CHANNEL2 and unknown icon states are not, by themselves, registration
    failures. Callers without a reliable recovery predicate always get the
    original crop. A recovered crop has exactly the calibrated dimensions.
    """
    def __init__(self):
        self._revision = None
        self.last = {}

    def extract(self, frame, rect, offset=(0, 0), *, key, revision=0,
                reference=None, validator=None):
        if revision != self._revision:
            self.last.clear()
            self._revision = revision
        nominal = extract(frame, rect, offset)
        self.last[key] = {'shift': (0, 0), 'reason': 'calibrated_position'}
        if nominal is None:
            self.last[key]['reason'] = 'roi_unavailable'
            return None
        if validator is None or validator(nominal):
            return nominal
        # Nearest fixed-size candidate first. Never register against a cached
        # live-frame border: changing bar fill/scenery is not a UI displacement.
        l, t, r, b = rect
        shifts = sorted(((dx, dy) for dy in range(-ROI_MARGIN, ROI_MARGIN+1)
                         for dx in range(-ROI_MARGIN, ROI_MARGIN+1) if dx or dy),
                        key=lambda d: (d[0]*d[0]+d[1]*d[1], abs(d[0]), abs(d[1]), d))
        for dx, dy in shifts:
            candidate = extract(frame, (l+dx, t+dy, r+dx, b+dy), offset)
            if candidate is not None and validator(candidate):
                self.last[key] = {'shift': (dx, dy), 'reason': 'fallback_after_nominal_miss'}
                return candidate
        self.last[key]['reason'] = 'nominal_miss_no_recovery'
        return nominal


def bounds(regions):
    return (min(r[0] for r in regions), min(r[1] for r in regions),
            max(r[2] for r in regions), max(r[3] for r in regions))


def compact_regions(regions):
    result = list(dict.fromkeys(validate_region(r) for r in regions if r is not None))
    changed = True
    while changed:
        changed = False
        for i, first in enumerate(result):
            for j in range(i+1, len(result)):
                second = result[j]
                union = bounds((first, second))
                area = lambda r: (r[2]-r[0])*(r[3]-r[1])
                if area(union) <= 1.25*(area(first)+area(second)):
                    result[i] = union
                    del result[j]
                    changed = True
                    break
            if changed:
                break
    return tuple(sorted(result))


@dataclass
class RegionFrame:
    tiles: tuple

    def crop(self, rect):
        if rect is None:
            return None
        l,t,r,b = rect
        for region, pixels in self.tiles:
            x,y,right,bottom = region
            if x <= l < r <= right and y <= t < b <= bottom:
                return pixels[t-y:b-y,l-x:r-x]
        raise ValueError("ROI not in captured tiles")

    def copy(self):
        l,t,r,b = bounds([rect for rect,_ in self.tiles])
        frame = np.zeros((b-t,r-l,3),np.uint8)
        for (x,y,right,bottom),pixels in self.tiles:
            frame[y-t:bottom-t,x-l:right-l] = pixels
        return frame


def extract(frame, rect, offset=(0,0)):
    if rect is None:
        return None
    if isinstance(frame, RegionFrame):
        try:
            return frame.crop(rect)
        except ValueError:
            return None
    l,t,r,b = rect
    l,t,r,b = l-offset[0],t-offset[1],r-offset[0],b-offset[1]
    # Unavailable calibration is not a capture failure. Never return a clipped
    # or empty patch that could be mistaken for a valid sensor reading.
    if not (0 <= l < r <= frame.shape[1] and 0 <= t < b <= frame.shape[0]):
        return None
    return frame[t:b,l:r]
