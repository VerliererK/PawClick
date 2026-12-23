"""Windows foreground bounds and client-area capture."""

import sys


def grab_client(hwnd):
    """Return a Pillow RGB frame and its client origin in desktop pixels."""
    if sys.platform != "win32":
        raise NotImplementedError("HWND capture requires Windows")

    import ctypes
    from ctypes import wintypes
    from PIL import ImageGrab

    if not isinstance(hwnd, int) or hwnd <= 0:
        raise OSError("Invalid HWND")
    user32 = ctypes.WinDLL("user32")
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    origin = wintypes.POINT()
    if user32.IsIconic(hwnd) or not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        raise OSError("Invalid or minimized window")
    return ImageGrab.grab(window=hwnd), (origin.x, origin.y)


def foreground_region():
    if sys.platform != "win32":
        raise NotImplementedError("Active window capture requires Windows")

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    hwnd = user32.GetForegroundWindow()
    rect = wintypes.RECT()
    if not hwnd or user32.IsIconic(hwnd) or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        return None
    return rect.left, rect.top, width, height
