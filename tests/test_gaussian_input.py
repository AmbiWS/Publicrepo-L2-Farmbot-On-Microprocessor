"""Distribution, timing-budget and cancellation regressions with virtual HID."""
from contextlib import nullcontext
import math
import random
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from hid_controller.controller import InputController
from hid_controller.humanizer import MouseStep, bezier_correction, gaussian_point
from hid_controller.protocol import InputPaused, MOUSE_DOWN, MOUSE_MOVE, MOUSE_UP
from mouse_events.camera import CameraPlanner
from routine.sequence import SequenceCycle
from routine.timing import RoutineTiming


class GaussianInputTests(unittest.TestCase):
    def virtual_controller(self):
        clock, position, writes, waits = [0.], [0, 0], [], []

        def send(opcode, arg=0, *, dy=0, **kwargs):
            writes.append((opcode, arg, dy, clock[0]))
            if opcode == MOUSE_MOVE:
                position[0] += arg
                position[1] += dy

        transport = SimpleNamespace(session=nullcontext, send=send,
                                    set_enabled=lambda value: None)
        controller = InputController(transport=transport, rng=random.Random(41),
                                     read_cursor=lambda: tuple(position))
        controller.set_enabled(True)

        def wait(delay, token):
            controller._check(token)
            waits.append(delay)
            clock[0] += delay

        controller._wait = wait
        return controller, clock, position, writes, waits

    def test_drag_edges_reuse_budget_and_keep_packet_order(self):
        controller, clock, _, writes, waits = self.virtual_controller()
        steps = tuple(MouseStep(4, 0, .01) for _ in range(4))
        with patch('hid_controller.controller.time.monotonic', side_effect=lambda: clock[0]):
            controller.execute_mouse_steps(steps)
        self.assertAlmostEqual(clock[0], .04)
        self.assertTrue(.0002 <= waits[0] <= .0004)
        self.assertTrue(.0002-1e-12 <= waits[-1] <= .0004+1e-12)
        self.assertEqual([w[0] for w in writes], [MOUSE_DOWN]+[MOUSE_MOVE]*4+[MOUSE_UP])

    def test_cancelled_drag_has_no_settle_wait_before_release(self):
        controller, clock, _, writes, waits = self.virtual_controller()
        cancel = threading.Event()
        with patch('hid_controller.controller.time.monotonic', side_effect=lambda: clock[0]):
            with self.assertRaises(InputPaused):
                controller.execute_mouse_steps((MouseStep(4, 0, .01),), cancel=cancel,
                                               on_move=lambda *args: cancel.set())
        self.assertEqual([w[0] for w in writes], [MOUSE_DOWN, MOUSE_MOVE, MOUSE_UP])
        self.assertEqual(writes[-1][3], writes[-2][3])

    def test_arrival_tail_retains_report_speed_and_exact_endpoint(self):
        controller, clock, position, writes, waits = self.virtual_controller()
        path = SimpleNamespace(generate=lambda *args: ())
        with patch('hid_controller.controller.time.monotonic', side_effect=lambda: clock[0]):
            controller.move_to(300, 200, jitter_radius=0, bounds=(300, 200, 310, 210),
                               path=path, ensure_arrival=True)
        self.assertEqual(position, [300, 200])
        moves = [w for w in writes if w[0] == MOUSE_MOVE]
        self.assertEqual(len(moves), math.ceil(300/48))
        self.assertTrue(all(max(abs(w[1]), abs(w[2])) <= 48 for w in moves))
        self.assertLessEqual(clock[0], len(moves)*.008)
        self.assertTrue(all(.0078 <= delay <= .008 for delay in waits))
        self.assertGreater(len(set(waits)), 1)

    def test_small_curves_preserve_sum_and_report_bounds(self):
        rng = random.Random(7)
        for dx in range(-96, 97):
            for dy in (-96, -1, 0, 1, 96):
                parts = bezier_correction(dx, dy, rng=rng)
                self.assertEqual(tuple(map(sum, zip(*parts))), (dx, dy))
                self.assertTrue(all(max(map(abs, part)) <= 48 for part in parts))

    def test_camera_correction_adds_no_steps_or_duration(self):
        base = CameraPlanner(random.Random(8)).plan(1800, degrees=90, direction=1)
        with patch('mouse_events.camera.correction', return_value=(-5, 0)):
            corrected = CameraPlanner(random.Random(8)).plan(1800, degrees=90, direction=1, micro=True)
        self.assertEqual([s.delay for s in base.steps], [s.delay for s in corrected.steps])
        self.assertEqual([s.dy for s in base.steps], [s.dy for s in corrected.steps])
        self.assertEqual(sum(s.dx for s in corrected.steps), 445)

    def test_gaussian_points_stay_inside_safe_region(self):
        rng = random.Random(2)
        self.assertEqual(gaussian_point((4, 8, 5, 9), rng=rng), (4, 8))
        points = [gaussian_point((10, 20, 100, 60), rng=rng) for _ in range(2000)]
        self.assertTrue(all(10 <= x < 100 and 20 <= y < 60 for x, y in points))
        self.assertAlmostEqual(sum(x for x, _ in points)/len(points), 54.5, delta=1)

    def test_new_deadline_jitter_never_extends_selection_or_first_primary(self):
        cycle = SequenceCycle(random.Random(7))
        samples = []
        for _ in range(1000):
            cycle.selected_zone(100)
            self.assertTrue(101.496 <= cycle.next_zone_at <= 101.5)
            cycle.resume_after_refresh(100)
            self.assertTrue(100.03 <= cycle.next_key_at <= 100.12)
            self.assertTrue(100.296 <= cycle.primary_due <= 100.3)
            self.assertTrue(102.994 <= cycle.recovery_until <= 103.006)
            samples.append(cycle.next_key_at-100)
        self.assertAlmostEqual(sum(samples)/len(samples), .075, delta=.002)
        timing = RoutineTiming(random.Random(9))
        self.assertTrue(all(2 <= timing.auto_pulse_check() <= 4 for _ in range(1000)))
