"""Win32 foreground-window inspection (ctypes only)."""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes as wt

from detection import WinInfo

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GA_ROOT = 2
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_CHILD = 0x40000000
MONITOR_DEFAULTTONEAREST = 2
DWMWA_CLOAKED = 14


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wt.DWORD),
    ]


WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.GetForegroundWindow.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.IsIconic.argtypes = [wt.HWND]
user32.IsIconic.restype = wt.BOOL
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wt.LONG
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
user32.MonitorFromWindow.restype = wt.HANDLE
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wt.BOOL

kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)
]
kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL

dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long


def _window_text(hwnd) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(min(length, 1024) + 1)
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def _class_name(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(257)
    user32.GetClassNameW(hwnd, buf, len(buf))
    return buf.value


def _process_info(pid: int) -> tuple[str, str]:
    """Return (exe_name, full_path). Both are '' when unavailable."""
    if not pid:
        return "", ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return "", ""
    try:
        size = wt.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return "", ""
        path = buf.value
        return os.path.basename(path), path
    finally:
        kernel32.CloseHandle(handle)


def _is_fullscreen(hwnd, rect: RECT) -> bool:
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not monitor:
        return False
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    m = info.rcMonitor
    tol = 4
    return (
        rect.left <= m.left + tol
        and rect.top <= m.top + tol
        and rect.right >= m.right - tol
        and rect.bottom >= m.bottom - tol
    )


def get_window_info(hwnd, allow_minimized: bool = False) -> WinInfo | None:
    if not hwnd:
        return None
    try:
        hwnd = int(hwnd)
    except (TypeError, ValueError):
        return None

    root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    if not user32.IsWindowVisible(root):
        return None
    if user32.IsIconic(root) and not allow_minimized:
        return None

    cloaked = wt.DWORD(0)
    try:
        if (
            dwmapi.DwmGetWindowAttribute(
                root, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
            )
            == 0
            and cloaked.value
        ):
            return None
    except OSError:
        pass

    style = user32.GetWindowLongW(root, GWL_STYLE)
    exstyle = user32.GetWindowLongW(root, GWL_EXSTYLE)
    if (style & WS_CHILD) or (exstyle & WS_EX_TOOLWINDOW):
        return None

    rect = RECT()
    if not user32.GetWindowRect(root, ctypes.byref(rect)):
        return None
    if rect.right - rect.left <= 0 or rect.bottom - rect.top <= 0:
        return None

    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
    exe, path = _process_info(pid.value)

    title = _window_text(root)
    cls = _class_name(root)
    fullscreen = _is_fullscreen(root, rect)

    return WinInfo(
        hwnd=root,
        title=title,
        cls=cls,
        exe=exe,
        exe_path=path,
        pid=pid.value,
        fullscreen=fullscreen,
        rect=(rect.left, rect.top, rect.right, rect.bottom),
    )


def get_foreground_info() -> WinInfo | None:
    return get_window_info(user32.GetForegroundWindow())


def iter_windows(allow_minimized: bool = True) -> list[WinInfo]:
    """Return every visible top-level window with a process (incl. minimized).

    Minimized windows are included because OBS's application audio capture
    can match them, and a minimized game in the background should still be
    selectable from the tool's source dropdown.
    """
    results: list[WinInfo] = []

    def _callback(hwnd, _lparam):
        try:
            info = get_window_info(hwnd, allow_minimized=allow_minimized)
        except Exception:
            info = None
        if info is not None:
            results.append(info)
        return True

    callback = WNDENUMPROC(_callback)
    user32.EnumWindows(callback, 0)
    return results
