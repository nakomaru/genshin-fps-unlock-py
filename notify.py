"""Shows a Windows notification from a script with no window of its own."""

import ctypes
import time
from ctypes import wintypes

NIM_ADD, NIM_DELETE = 0, 2
NIF_ICON, NIF_TIP, NIF_INFO = 0x2, 0x4, 0x10
NIIF_WARNING = 2
IDI_WARNING = 32515
HWND_MESSAGE = -3
# The notification goes away with its tray icon.
VISIBLE_SECONDS = 10


class NotifyIconData(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HANDLE), ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HANDLE),
    ]


user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, wintypes.HWND, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_void_p]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.LoadIconW.restype = wintypes.HANDLE
user32.LoadIconW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NotifyIconData)]


def warn(title: str, message: str, seconds: float = VISIBLE_SECONDS) -> bool:
    """Shows a warning, waits while it is visible, and returns whether Windows accepted it."""
    window = user32.CreateWindowExW(0, "STATIC", title, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None)
    if not window:
        return False
    try:
        data = NotifyIconData(
            cbSize=ctypes.sizeof(NotifyIconData), hWnd=window, uID=1, uFlags=NIF_ICON | NIF_TIP | NIF_INFO,
            hIcon=user32.LoadIconW(None, IDI_WARNING), szTip=title[:127],
            szInfo=message[:255], szInfoTitle=title[:63], dwInfoFlags=NIIF_WARNING)
        if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(data)):
            return False
        time.sleep(seconds)
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(data))
        return True
    finally:
        user32.DestroyWindow(window)
