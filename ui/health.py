"""Extensible operational checks. These cannot detect or certify anti-cheat safety."""
from display_terms import roi_label
from dataclasses import dataclass
import time
from .roi_editor import primary_metrics, primary_pixel_size


@dataclass(frozen=True)
class HealthIssue:
    code: str
    reason: str


class HealthMonitor:
    def __init__(self, window):
        self.window = window
        self.initial_display = primary_metrics()
        self._worker_error_since = None
        self.rules = [self.display, self.worker, self.input, self.capture_exclusion, self.configuration]

    def input(self):
        if self.window.zone_routine is not None and self.window.zone_routine.error:
            return HealthIssue("ZONE_ROUTINE_FAILED", self.window.zone_routine.error)
        hot_test = self.window.hot_test
        if hot_test is not None and hot_test.error:
            return HealthIssue("HOT_TEST_FAILED", hot_test.error)
        scheduler = self.window.mouse_scheduler
        if scheduler is not None and (scheduler.error or scheduler.consumer.error):
            return HealthIssue("MOUSE_EVENT_FAILED", scheduler.error or scheduler.consumer.error)
        controller = self.window.input_controller
        if controller is not None and controller.error:
            return HealthIssue("INPUT_FAILED", "Input error: " + controller.error)

    def capture_exclusion(self):
        for widget in (self.window, *self.window.roi_editor.frames.values()):
            if widget.capture_exclusion_error:
                return HealthIssue("CAPTURE_EXCLUSION_FAILED", "Could not exclude the menu or region frame from capture: " + widget.capture_exclusion_error)

    def check(self):
        for rule in self.rules:
            issue = rule()
            if issue is not None:
                return issue
        return None

    def display(self):
        current = primary_metrics()
        if current != self.initial_display:
            if not self.window.routine_running:
                self.initial_display = current
                return None
            return HealthIssue("DISPLAY_CHANGED", "The primary display, resolution or DPI scale changed. Recheck the regions.")

    def worker(self):
        worker = self.window.worker
        if worker is None or worker.ident is None:
            return None
        now = time.monotonic()
        error = worker.failure or worker.last_error
        if not worker.is_alive():
            return HealthIssue("WORKER_STOPPED", "The background VisionWorker stopped unexpectedly.")
        if error:
            if self._worker_error_since is None:
                self._worker_error_since = now
                from routine.diagnostics import trace
                trace("capture_recovery_wait", error=error, grace_seconds=10.)
            if now-self._worker_error_since >= 10.:
                return HealthIssue("VISION_FAILED", f"Capture did not recover within 10 seconds: {error}")
            return None
        if self._worker_error_since is not None:
            from routine.diagnostics import trace
            trace("capture_recovered", elapsed_ms=(now-self._worker_error_since)*1000)
            self._worker_error_since = None
        if now-worker.heartbeat > 10:
            return HealthIssue("WORKER_STALLED", "VisionWorker has not responded for over 10 seconds. Routine stopped; capture recovery continues.")

    def configuration(self):
        config = self.window.config
        settings = config.try_snapshot()
        if settings is None:
            return None  # The heartbeat rule handles a blocked capture call.
        width, height = primary_pixel_size()
        if self.window.routine_running:
            for name, rect in (("Mouse", settings.mouse_region), ("Clicks", settings.click_region)):
                if rect is not None and (rect[2] > width or rect[3] > height):
                    return HealthIssue("MOUSE_REGION_OUTSIDE_SCREEN", f"Region «{name}» extends beyond the primary display.")
            for name, rect in settings.rois.items():
                if rect is not None and (rect[2] > width or rect[3] > height):
                    return HealthIssue("ROI_OUTSIDE_SCREEN", f"Region {roi_label(name)} extends beyond the primary display.")
            missing = [roi_label(name) for name in ("channel1", "channel2", "channel3") if settings.rois[name] is None] if self.window.routine_enabled else []
            if missing:
                return HealthIssue("ROI_NOT_CONFIGURED", "Configure these regions before starting: " + ", ".join(missing))
