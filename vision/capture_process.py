"""DXGI isolation: bounded parent waits, one shared frame, no Qt or HID in child.

Only small control messages travel through the pipe. Sending pixel arrays through
a pipe can strand recv() halfway through a large message when a driver hangs.
The single shared buffer is never overwritten until the parent requests a grab.
"""
import multiprocessing as channel3
from multiprocessing.shared_memory import SharedMemory
import threading
import time
import numpy as np
from .capturer import ScreenCapturer
from .config import validate_region
from .regions import RegionFrame, compact_regions, bounds


def _capture_child(connection, factory=None):
    capture, memory = None, None
    try:
        # Spawned capture processes do not inherit Qt's DPI initialization.
        # DXGI output bounds and ROI coordinates must both be physical pixels.
        if factory is None:
            from .dpi import enable_physical_pixels
            enable_physical_pixels()
        capture = ScreenCapturer() if factory is None else factory()
        while True:
            command, region = connection.recv()
            if command == "close":
                break
            try:
                tiles = region if command == "regions" else None
                envelope = bounds(tiles) if tiles else region
                frame = capture.grab_full() if envelope is None else capture.grab_region(envelope)
                error = capture.last_error
                epoch = getattr(capture, "epoch", 0)
                metadata = None
                if frame is not None and not error:
                    if frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] != 3:
                        raise ValueError("Capture must return uint8 BGR image")
                    if frame.nbytes > 128 * 1024 * 1024:
                        raise ValueError("Capture exceeds 128 MiB frame limit")
                    if tiles:
                        l,t,_,_ = envelope
                        pieces = [np.ascontiguousarray(frame[y-t:b-t,x-l:r-l]).reshape(-1)
                                  for x,y,r,b in tiles]
                        payload = np.concatenate(pieces)
                    else:
                        payload = frame
                    if memory is None or memory.size < payload.nbytes:
                        if memory is not None:
                            memory.close()
                            memory.unlink()
                        memory = SharedMemory(create=True, size=payload.nbytes)
                    np.ndarray(payload.shape, np.uint8, buffer=memory.buf)[:] = payload
                    metadata = (memory.name, payload.shape, tiles)
                connection.send((None if error is None else str(error)[:1024], epoch, metadata))
            except Exception as exc:
                connection.send((f"{type(exc).__name__}: {exc}"[:1024], getattr(capture, "epoch", 0), None))
    except (EOFError, BrokenPipeError, OSError):
        pass
    finally:
        # These native calls may hang too. Parent bounds graceful close and completions
        # this process if necessary; it never waits for DXGI on a GUI thread.
        try:
            if memory is not None:
                try:
                    memory.close()
                finally:
                    memory.unlink()
        finally:
            try:
                if capture is not None:
                    capture.release()
            finally:
                connection.close()


class IsolatedScreenCapturer:
    """One outstanding request, bounded startup/grab/close, retry backoff.

    factory is a module-level, spawn-picklable test backend factory. Production
    uses ScreenCapturer in the child process. No third-party files are patched.
    """
    def __init__(self, *, timeout=.75, startup_timeout=2.5, retry_delay=1., factory=None):
        self.timeout, self.startup_timeout, self.retry_delay = timeout, startup_timeout, retry_delay
        self._factory = factory
        self._context = channel3.get_context("spawn")
        self._process = self._connection = None
        self._cancel = threading.Event()
        self._closed = False
        self._retry_at = 0.
        self._child_epoch = None
        self.epoch = 0
        self.last_error = None

    def cancel(self):
        """May be called by the UI; actual process cleanup stays on the worker."""
        self._cancel.set()

    def _dispose(self, graceful=False):
        process, connection = self._process, self._connection
        self._process = self._connection = None
        if connection is not None:
            if graceful:
                try:
                    connection.send(("close", None))
                except (BrokenPipeError, EOFError, OSError):
                    pass
            connection.close()
        if process is not None:
            if process.pid is None:  # Process.start() itself failed.
                process.close()
                return
            process.join(.15 if graceful else 0)
            if process.is_alive():
                process.terminate()
                process.join(.5)
            if process.is_alive():
                process.kill()
                process.join(.5)
            if process.is_alive():
                raise TimeoutError("Capture subprocess did not terminate")
            process.close()

    def _grab(self, region, command="grab"):
        if self._closed:
            raise RuntimeError("Capturer is released")
        if self._cancel.is_set() or time.monotonic() < self._retry_at:
            return None
        try:
            starting = self._process is None
            if starting:
                parent, child = self._context.Pipe()
                process = self._context.Process(target=_capture_child, args=(child, self._factory),
                                                name="dxgi-capture", daemon=True)
                self._connection, self._process = parent, process
                try:
                    process.start()
                finally:
                    child.close()
                self.epoch += 1
                self._child_epoch = None
            self._connection.send((command, region))
            deadline = time.monotonic() + (self.startup_timeout if starting else self.timeout)
            while not self._connection.poll(.025):
                if self._cancel.is_set():
                    self._dispose()
                    return None
                if time.monotonic() >= deadline:
                    raise TimeoutError("DXGI capture response deadline exceeded")
            error, epoch, metadata = self._connection.recv()
            if epoch != self._child_epoch:
                self.epoch += 1
                self._child_epoch = epoch
            self.last_error = error
            if error or metadata is None:
                return None
            name, shape, tiles = metadata
            memory = SharedMemory(name=name)
            try:
                pixels = np.ndarray(shape, np.uint8, buffer=memory.buf).copy()
                if not tiles:
                    return pixels
                offset, result = 0, []
                for rect in tiles:
                    l,t,r,b = rect
                    count = (r-l)*(b-t)*3
                    result.append((rect,pixels[offset:offset+count].reshape(b-t,r-l,3)))
                    offset += count
                if offset != pixels.size:
                    raise ValueError("Invalid sparse capture payload")
                return RegionFrame(tuple(result))
            finally:
                memory.close()
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            self.epoch += 1
            self._dispose()
            self._retry_at = time.monotonic() + self.retry_delay
            return None

    def grab_full(self):
        return self._grab(None)

    def grab_region(self, region):
        return self._grab(validate_region(region))

    def grab_regions(self, regions):
        regions = compact_regions(regions)
        return self._grab(regions,"regions") if regions else self.grab_full()

    def release(self):
        self._cancel.set()
        self._dispose(graceful=True)
        self._closed = True
