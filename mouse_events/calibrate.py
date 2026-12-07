"""Explicit horizontal calibration test. No output unless --counts is provided."""
import argparse
import time
from hid_controller import InputController
from .camera import CameraPlanner


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counts", type=int, required=True, help="Signed horizontal HID counts, e.g. 200")
    parser.add_argument("--duration", type=float, default=1.5)
    parser.add_argument("--delay", type=float, default=5)
    args = parser.parse_args(argv)
    if not 1 <= abs(args.counts) <= 20000 or not .8 <= args.duration <= 5 or not 2 <= args.delay <= 30:
        parser.error("counts: +/-1..20000, duration: .8..5, delay: 2..30")
    plan = CameraPlanner().plan(abs(args.counts), degrees=360, direction=1 if args.counts > 0 else -1,
                                duration=args.duration, vertical=False)
    print(f"In {args.delay}s: RMB down, {args.counts} horizontal HID counts, RMB up; vertical=0")
    time.sleep(args.delay)
    with InputController() as controller:
        controller.set_enabled(True)
        controller.execute_mouse_steps(plan.steps)
    print("Done. Compare orientation with the chosen landmark; no angle was measured automatically.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
