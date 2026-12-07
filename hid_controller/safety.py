"""Shared stop latch and GUI lease. No Qt, capture, config locks or HID waits."""
from dataclasses import dataclass
import logging
import math
import threading
import time


@dataclass(frozen=True)
class StopReason:
    code: str
    message: str


TRANSIENT_STOPS = {"UI_LEASE_EXPIRED", "VISION_NOT_FRESH"}


class InputSafety:
    def __init__(self, controller, *, cancellations=(), transient_cancellations=None,
                 timeout=.75, clock=time.monotonic, input_check=None):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Input lease timeout must be positive and finite")
        if controller._safety is not None:
            raise ValueError("Input controller already has a safety supervisor")
        self.controller, self.timeout, self.clock = controller, timeout, clock
        self._lock, self._lifecycle = threading.RLock(), threading.RLock()
        self._cancellations = tuple(cancellations)
        self._transient_cancellations = (None if transient_cancellations is None
                                        else tuple(transient_cancellations))
        # Must be bounded and independent of Qt/config/native calls.
        self._input_check = input_check
        self._armed = self._permitted = self._closed = False
        self._deadline = 0.
        self._reason = None
        self._stopped_at = None
        self._serial = self._cleaned = 0
        self._cleanup_failed = False
        self._wake, self._shutdown = threading.Event(), threading.Event()
        controller._safety = self
        controller.set_enabled(False)
        controller.transport.set_permission_check(self.allows)
        self._thread = threading.Thread(target=self._run, name="input-supervisor", daemon=True)
        self._thread.start()

    @property
    def reason(self):
        with self._lock:
            return self._reason

    def _revoke(self, reason=None):
        # Called under _lock. set_enabled(False) only flips generation/events;
        # RELEASE_ALL/close happens on the transport thread, not under this lock.
        if reason is not None and (self._reason is None or
                (self._reason.code in TRANSIENT_STOPS and reason.code not in TRANSIENT_STOPS)):
            self._reason = reason
            self._stopped_at = self.clock()
            from routine.diagnostics import trace
            trace("input_safety_stop", code=reason.code, detail=reason.message if hasattr(reason, "message") else str(reason))
        self._armed = self._permitted = False
        self.controller.set_enabled(False)
        self._serial += 1
        self._wake.set()

    def _expire(self):
        if self._armed and self._permitted and self.clock() >= self._deadline:
            self._revoke(StopReason("UI_LEASE_EXPIRED",
                                    "Input paused: Waiting for the UI to respond"))
        elif self._armed and self._permitted and self._input_check is not None:
            try:
                issue = self._input_check()
            except Exception:
                issue = StopReason("INPUT_CHECK_FAILED", "Capture health check failed. Start the routine again.")
            if issue is not None:
                self._revoke(issue)

    def allows(self):
        """Also checked at the final HID write boundary, including PING."""
        with self._lock:
            self._expire()
            return self._armed and self._permitted and not self._closed and self._reason is None

    def heartbeat(self):
        """Only the GUI calls this; renewal alone never re-enables input."""
        with self._lock:
            self._expire()
            if self._armed:
                self._deadline = self.clock()+self.timeout
            return self._reason

    def set_allowed(self, allowed):
        with self._lock:
            self._expire()
            if allowed and self._armed and not self._permitted:
                self._deadline = self.clock()+self.timeout
            self._permitted = bool(allowed) and self._armed and not self._closed and self._reason is None
            self.controller.set_enabled(self._permitted)
            return self._permitted

    @property
    def transient_pending(self):
        with self._lock:
            return (not self._closed and not self._cleanup_failed and self._reason is not None
                    and self._reason.code in TRANSIENT_STOPS and self._stopped_at is not None
                    and self.clock()-self._stopped_at <= 15.)

    def recover_transient(self):
        """GUI-only retry after a short stall; old work must be cancelled first.

        Never wait for cleanup on the GUI thread. A later GUI permission update
        checks visibility/device/alerts before enabling a new input generation.
        """
        if not self._lifecycle.acquire(blocking=False):
            return False
        try:
            with self._lock:
                if not self.transient_pending or self._serial != self._cleaned:
                    return False
                if self._input_check is not None:
                    try:
                        if self._input_check() is not None:
                            return False
                    except Exception:
                        self._revoke(StopReason("INPUT_CHECK_FAILED", "Capture health check failed. Start the routine again."))
                        return False
                self._reason = None
                self._stopped_at = None
                self._armed = True
                self._permitted = False
                self._deadline = self.clock()+self.timeout
                logging.getLogger(__name__).info("Input restored after a brief UI or capture delay")
                return True
        finally:
            self._lifecycle.release()

    def _drain(self):
        # Serialize cleanup with explicit rearm. Old cancellation callbacks must
        # finish before a new run can be enabled. Never call Qt from callbacks.
        with self._lifecycle:
            while True:
                with self._lock:
                    serial = self._serial
                    if serial == self._cleaned:
                        return
                    transient = self._reason is not None and self._reason.code in TRANSIENT_STOPS
                    callbacks = (self._transient_cancellations if transient and self._transient_cancellations is not None
                                 else self._cancellations)
                for cancel in callbacks:
                    try:
                        cancel()
                    except Exception:
                        logging.getLogger(__name__).exception("Input producer cancellation failed")
                        with self._lock:
                            self._cleanup_failed = True
                            self._reason = StopReason("STOP_CLEANUP_FAILED", "Could not cancel input. Restart the application.")
                with self._lock:
                    self._cleaned = serial

    def arm(self):
        """Explicit user Start only. Cancel old work before clearing the latch."""
        with self._lifecycle:
            self.stop()
            with self._lock:
                if self._closed or self._cleanup_failed:
                    return False
                self._reason = None
                self._stopped_at = None
                self._armed = True
                self._deadline = self.clock()+self.timeout
                return True

    def request_stop(self, reason=None):
        """Revoke writes immediately; let the supervisor drain producers off Qt."""
        with self._lock:
            self._revoke(reason)

    def try_arm(self):
        """Fast start: never wait for an old producer's lifecycle cleanup."""
        if not self._lifecycle.acquire(blocking=False):
            return False
        try:
            with self._lock:
                if self._closed or self._cleanup_failed or self._cleaned != self._serial:
                    self._wake.set()
                    return False
                self.controller.set_enabled(False)
                self._reason = None
                self._stopped_at = None
                self._armed = True
                self._permitted = False
                self._deadline = self.clock()+self.timeout
                return True
        finally:
            self._lifecycle.release()

    def stop(self, reason=None):
        with self._lock:
            self._revoke(reason)
        self._drain()

    def arm_reset_recovery(self):
        """One recovery action after RESET only; other stop latches stay closed.

        Routine producers have already been cancelled. GUI lease and capture checks
        still apply, and completion must stop input again without restarting routine.
        """
        with self._lifecycle:
            self._drain()
            with self._lock:
                if (self._closed or self._cleanup_failed or self._reason is None
                        or self._reason.code != "RESET"):
                    return False
                self._reason = None
                self._armed = True
                self._permitted = False
                self._deadline = self.clock()+self.timeout
                return True

    def _run(self):
        try:
            while not self._shutdown.is_set():
                self._wake.wait(.025)
                self._wake.clear()
                with self._lock:
                    self._expire()
                self._drain()
        except Exception:
            logging.getLogger(__name__).exception("Input supervisor failed")
            with self._lock:
                self._revoke(StopReason("INPUT_SUPERVISOR_FAILED", "Input supervisor failed. Restart the application."))
                self._cleanup_failed = True
            self._drain()

    def close(self, timeout=5):
        with self._lock:
            self._closed = True
        self.stop()
        self._shutdown.set()
        self._wake.set()
        if threading.current_thread() is not self._thread:
            self._thread.join(timeout)
            if self._thread.is_alive():
                raise TimeoutError("Waiting for input supervisor shutdown")
