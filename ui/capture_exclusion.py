"""Exclude this application's own controls from desktop capture on Windows."""
import ctypes
from ctypes import wintypes
import sys
from PySide6.QtWidgets import QApplication


def exclude_from_capture(widget):
    """Return an error description, or None after applying and verifying affinity."""
    if QApplication.platformName() != "windows":
        return None  # Offscreen Qt tests have no native desktop surface.
    try:
        if sys.getwindowsversion().build < 19041:
            raise RuntimeError("Windows 10 version 2004 or later is required")
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        setter = user32.SetWindowDisplayAffinity
        setter.argtypes, setter.restype = [wintypes.HWND, wintypes.DWORD], wintypes.BOOL
        getter = user32.GetWindowDisplayAffinity
        getter.argtypes, getter.restype = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL
        handle = int(widget.winId())
        if not setter(handle, 0x11):
            raise ctypes.WinError(ctypes.get_last_error())
        value = wintypes.DWORD()
        if not getter(handle, ctypes.byref(value)):
            raise ctypes.WinError(ctypes.get_last_error())
        if value.value != 0x11:
            raise RuntimeError("Windows could not exclude the window from capture")
        return None
    except Exception as exc:
        return str(exc)
