"""Initialize native capture coordinates before creating any DXGI resources."""
import ctypes
import sys


def enable_physical_pixels():
    if sys.platform != "win32":
        return
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        set_process = user32.SetProcessDpiAwarenessContext
        set_process.argtypes = [ctypes.c_void_p]
        set_process.restype = ctypes.c_bool
        set_process(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
        # A manifest may have fixed process awareness already. Set the owning
        # capture thread explicitly as well, before DXGI enumerates monitors.
        set_thread = user32.SetThreadDpiAwarenessContext
        set_thread.argtypes = [ctypes.c_void_p]
        set_thread.restype = ctypes.c_void_p
        if set_thread(ctypes.c_void_p(-4)):
            return
    except AttributeError:
        pass
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()
