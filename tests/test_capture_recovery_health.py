import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ui.health import HealthMonitor
from vision.config import VisionConfig
from vision.worker import VisionWorker
from tests.test_capture_resilience import SyntheticCapture, until


class RecoveryTests(unittest.TestCase):
    def test_short_capture_error_gets_grace_and_recovery_clears_timer(self):
        worker = SimpleNamespace(ident=1, failure=None, last_error="DXGI unavailable",
                                 heartbeat=100., is_alive=lambda: True)
        window = SimpleNamespace(worker=worker)
        with patch("ui.health.primary_metrics", return_value=(1920, 1080)):
            health = HealthMonitor(window)
        with patch("ui.health.time.monotonic", return_value=100.):
            self.assertIsNone(health.worker())
        with patch("ui.health.time.monotonic", return_value=103.):
            self.assertIsNone(health.worker())
        with patch("ui.health.time.monotonic", return_value=110.1):
            self.assertEqual(health.worker().code, "VISION_FAILED")
        worker.last_error, worker.heartbeat = None, 111.
        with patch("ui.health.time.monotonic", return_value=111.):
            self.assertIsNone(health.worker())
        self.assertIsNone(health._worker_error_since)

    def test_real_worker_clears_error_latch_only_after_valid_frame(self):
        capture = SyntheticCapture()
        capture.unchanged = True
        capture.last_error = "DXGI temporarily unavailable"
        worker = VisionWorker(VisionConfig(), capturer=capture)
        self.addCleanup(worker.stop)
        worker.start()
        until(lambda: worker.failure is not None)
        self.assertFalse(worker.get_snapshot().valid)
        self.assertIsNotNone(worker.input_issue())
        capture.last_error = None
        time.sleep(.15)
        self.assertIsNotNone(worker.failure)  # No new image yet.
        capture.unchanged = False
        until(lambda: worker.get_snapshot().valid and worker.failure is None)
        self.assertIsNone(worker.input_issue())
