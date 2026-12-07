"""Share CPU with input: avoid one native thread pool per image analysis lane."""
import threading
import cv2

_lock = threading.Lock()
_configured = False


def configure_image_runtime():
    global _configured
    with _lock:
        if not _configured:
            cv2.setNumThreads(1)
            cv2.ocl.setUseOpenCL(False)
            _configured = True
