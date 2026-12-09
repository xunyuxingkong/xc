"""Position just the desktop window and a Xournal++ editor we launched."""
import ctypes
import sys
from ctypes import wintypes


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


class NativeWindows:
    def __init__(self):
        if sys.platform != "win32":
            raise RuntimeError("并排打开仅支持 Windows。")
        self.api = api = ctypes.WinDLL("user32", use_last_error=True)
        self.callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        api.EnumWindows.argtypes = [self.callback, wintypes.LPARAM]
        api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        api.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        api.IsWindowVisible.argtypes = [wintypes.HWND]
        api.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        api.MonitorFromWindow.restype = wintypes.HMONITOR
        api.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]
        api.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT]

    def editor_window(self, pid, draft_name):
        matches = []

        @self.callback
        def collect(hwnd, _):
            owner = wintypes.DWORD()
            self.api.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid and self.api.IsWindowVisible(hwnd):
                title = ctypes.create_unicode_buffer(512)
                self.api.GetWindowTextW(hwnd, title, len(title))
                if title.value.lstrip("* ") == f"{draft_name} - Xournal++":
                    matches.append(hwnd)
            return True

        self.api.EnumWindows(collect, 0)
        return matches[0] if len(matches) == 1 else None

    def arrange(self, left, right):
        monitor = self.api.MonitorFromWindow(left, 2)
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if not monitor or not self.api.GetMonitorInfoW(monitor, ctypes.byref(info)):
            raise OSError("无法识别当前显示器的可用区域")
        rect = info.work
        width = rect.right - rect.left
        if width < 1000:
            raise ValueError("当前显示区域过窄")
        midpoint = rect.left + width // 2
        for hwnd, x, w in ((left, rect.left, width // 2), (right, midpoint, rect.right - midpoint)):
            # Do not steal focus or change global stacking. Allow cross-process placement.
            if not self.api.SetWindowPos(hwnd, None, x, rect.top, w, rect.bottom - rect.top, 0x4014):
                raise OSError("Windows 拒绝移动或调整窗口")
