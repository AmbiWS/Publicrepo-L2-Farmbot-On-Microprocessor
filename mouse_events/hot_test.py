"""Continuous selected-event tests while hidden; explicit camera calibration."""
import threading
from hid_controller.humanizer import gauss_delay
from hid_controller.protocol import InputPaused
from .camera import CameraPlanner
from .cursor import CursorHandler
from .events import CursorMove, GroundClick
from .ground_click import GroundClickHandler


class HotTest:
    def __init__(self, controller, config=None):
        self.controller = controller
        self.config = config
        self.mode = "camera"
        self.state = "idle"
        self.counts = 100
        self.completed_counts = None
        self.error = None
        self._cancel = threading.Event()
        self._thread = None

    @property
    def active(self):
        return self.state in ("armed", "running")

    @property
    def stopping(self):
        return not self.active and self._thread is not None and self._thread.is_alive()

    def arm(self, counts):
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError("Previous test is still stopping")
        if type(counts) is not int or not 1 <= counts <= 20000:
            raise ValueError("Sensor Test counts must be 1..20000")
        self.counts = counts
        self.mode = "camera"
        self.completed_counts = None
        self.error = None
        self._cancel = threading.Event()
        self.state = "armed"

    def arm_cursor(self):
        if self.config is None or self.config.snapshot().mouse_region is None:
            return False
        self.arm(100)
        self.mode = "cursor"
        return True

    def arm_click(self):
        if self.config is None or self.config.snapshot().click_region is None:
            return False
        self.arm(100)
        self.mode = "click"
        return True

    def cancel(self):
        self._cancel.set()
        if self.active:
            self.state = "cancelled"

    def start_if_hidden(self):
        if self.state != "armed" or not self.controller.enabled:
            return
        self.state = "running"
        self._thread = threading.Thread(target=self._run, name="hot-input-test", daemon=True)
        self._thread.start()

    def _run(self):
        try:
            if self.mode in ("cursor", "click"):
                handler = (GroundClickHandler if self.mode == "click" else CursorHandler)(self.controller, self.config)
                request = GroundClick if self.mode == "click" else CursorMove
                while not self._cancel.is_set():
                    handler(request(), self._cancel)
                    self._cancel.wait(gauss_delay(.5, .1, .3, .8))
            else:
                plan = CameraPlanner().plan(self.counts, degrees=360, direction=1, duration=1.5, vertical=False)
                self.controller.execute_mouse_steps(plan.steps, cancel=self._cancel)
            if self._cancel.is_set():
                self.state = "cancelled"
            else:
                self.completed_counts = self.counts if self.mode == "camera" else None
                self.state = "done"
        except InputPaused:
            self.state = "cancelled"
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self.state = "failed"

    def close(self, timeout=5):
        self.cancel()
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise TimeoutError("Waiting for Sensor Test cleanup")
