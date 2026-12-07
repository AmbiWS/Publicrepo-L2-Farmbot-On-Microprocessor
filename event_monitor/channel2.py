"""CHANNEL2 telemetry contains numeric measurements and geometry, never screen text."""
from dataclasses import asdict
import math
from numbers import Real


def measurement_details(state, settings):
    value = getattr(state, 'channel2', None)
    valid = (isinstance(value, Real) and not isinstance(value, bool)
             and math.isfinite(value) and 0 <= value <= 100)
    reading = getattr(state, 'channel2_measurement', None)
    # A few right-edge columns can disappear under the bar's bevel/shading.
    # Keep the raw measurement; this is only a bounded notification tolerance.
    edge_pixels = (reading.width-1-reading.fill_end if reading is not None
                   and reading.fill_end is not None else None)
    edge_tolerance = bool(valid and reading is not None and reading.valid
        and reading.reason == 'measured_fill' and reading.width > 0
        and reading.value == value and 98. <= value < 99.
        and edge_pixels is not None and 0 <= edge_pixels <= 3
        and edge_pixels/reading.width <= .02)
    return {
        'value': float(value) if valid else None,
        'valid': bool(valid and (reading is None or reading.valid)),
        'measurement': asdict(reading) if reading is not None else None,
        'roi': settings.rois.get('channel2'),
        'hsv_range': settings.hsv_ranges.get('channel2'),
        'state_timestamp': getattr(state, 'timestamp', None),
        'value_kind': 'pixel_fill_percentage_not_ocr',
        'baseline_policy': 'absolute_percentage_no_learned_baseline',
        'within_edge_tolerance': edge_tolerance,
        'edge_missing_pixels': edge_pixels,
        'edge_tolerance_pixels': 3,
        'edge_tolerance_percent': 2.,
    }
