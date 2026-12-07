"""Primary-monitor DXGI capture, without game window/process inspection or GDI."""
import logging
import sys
import threading
import time
import numpy as np
from .config import Region, validate_region

log = logging.getLogger(__name__)


class ScreenCapturer:
    """Lazy creation keeps DXGI inside the worker thread.

    BetterCam caches cameras weakly. Drop the last reference before recreating;
    no private factory/cache modification is necessary.
    """
    def __init__(self, factory=None, retry_delay=1.0):
        # comtypes registers process-wide atexit cleanup. Import on the creating
        # (normally main/UI) thread, not for the first time inside VisionWorker:
        # otherwise its final CoUninitialize runs on the wrong thread under Qt.
        self._com = None
        self._com_owner = None
        if factory is None and sys.platform == "win32":
            import comtypes
            self._com = comtypes
        self._factory = factory
        self._camera = None
        self._lock = threading.RLock()
        self._closed = False
        self._retry_at = 0.0
        self._retry_delay = retry_delay
        self.last_error: str | None = None
        self.epoch = 0

    def _create(self):
        if self._factory is None:
            if self._com is not None and self._com_owner is None:
                self._com.CoInitialize()
                self._com_owner = threading.get_ident()
            import bettercam
            return bettercam.create(output_color="BGR")
        return self._factory(output_color="BGR")

    def _drop(self):
        camera, self._camera = self._camera, None
        if camera is not None:
            try:
                camera.release()
            except Exception:
                log.exception("DXGI release failed")

    def _grab(self, region):
        with self._lock:
            if self._closed:
                raise RuntimeError("Capturer is released")
            if self._com_owner is not None and self._com_owner != threading.get_ident():
                raise RuntimeError("DXGI capture must stay on its owning thread")
            if time.monotonic() < self._retry_at:
                return None
            try:
                if self._camera is None:
                    self._camera = self._create()
                    self.epoch += 1
                if region is not None and (region[2] > self._camera.width or region[3] > self._camera.height):
                    raise ValueError("ROI lies outside primary monitor")
                # BetterCam 1.0.0 returns None both for an unchanged desktop and
                # after replacing its DXGI duplicator. Only the former confirms
                # an old frame. Keep this version-specific detail in this adapter.
                duplicator = getattr(self._camera, "_duplicator", None)
                frame = self._camera.grab(region=region)
                if getattr(self._camera, "_duplicator", None) is not duplicator:
                    self.epoch += 1
                self.last_error = None
                return None if frame is None else np.array(frame, copy=True)
            except ValueError:
                raise
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.warning("DXGI unavailable; recreating after backoff: %s", self.last_error)
                self._drop()
                self._retry_at = time.monotonic() + self._retry_delay
                return None

    def grab_region(self, region: Region) -> np.ndarray | None:
        return self._grab(validate_region(region))

    def grab_full(self) -> np.ndarray | None:
        return self._grab(None)

    def release(self):
        with self._lock:
            if self._com_owner is not None and self._com_owner != threading.get_ident():
                raise RuntimeError("Release DXGI on the capture thread")
            self._drop()
            if self._com_owner is not None:
                self._com.CoUninitialize()
                self._com_owner = None
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.release()
