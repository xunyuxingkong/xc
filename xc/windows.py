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
        self.get_window_long = getattr(api, "GetWindowLongPtrW", api.GetWindowLongW)
        self.set_window_long = getattr(api, "SetWindowLongPtrW", api.SetWindowLongW)
        self.get_window_long.argtypes = [wintypes.HWND, ctypes.c_int]
        self.get_window_long.restype = ctypes.c_ssize_t
        self.set_window_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        self.set_window_long.restype = ctypes.c_ssize_t
        api.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
        api.SetParent.restype = wintypes.HWND
        api.GetParent.argtypes = [wintypes.HWND]
        api.GetParent.restype = wintypes.HWND
        api.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        api.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        api.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.HANDLE, wintypes.UINT]
        api.GetWindowDpiAwarenessContext.argtypes = [wintypes.HWND]
        api.GetWindowDpiAwarenessContext.restype = wintypes.HANDLE
        api.AreDpiAwarenessContextsEqual.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        api.IsWindow.argtypes = [wintypes.HWND]
        self.docked = {}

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

    def dock(self, editor, host):
        """Reparent an Xournal++ top-level window as a real Qt child window."""
        editor, host = int(editor), int(host)
        if editor in self.docked:
            self.resize_docked(editor, host)
            return
        handle = wintypes.HWND(editor)
        if not self.api.IsWindow(handle) or not self.api.IsWindow(wintypes.HWND(host)):
            raise ValueError("Xournal++ 或 Qt 草稿区窗口已关闭。")
        if not self.api.AreDpiAwarenessContextsEqual(
                self.api.GetWindowDpiAwarenessContext(editor), self.api.GetWindowDpiAwarenessContext(host)):
            raise ValueError("客户端和 Xournal++ 的 DPI 模式不同，请使用并排打开。")
        old_parent = int(self.api.GetParent(handle) or 0)
        old_style = self.get_window_long(handle, -16)
        old_ex_style = self.get_window_long(handle, -20)
        rect = wintypes.RECT()
        if not self.api.GetWindowRect(handle, ctypes.byref(rect)):
            raise OSError("无法读取 Xournal++ 窗口位置。")
        if old_parent:
            raise ValueError("Xournal++ 窗口已有父窗口，无法安全停靠。")
        self.docked[editor] = (old_parent, old_style, old_ex_style,
                               (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top))
        # GTK still treats its window as a toplevel. Keeping its frame avoids
        # GTK rebuilding the frame when focus returns to the editor.
        style = (old_style & ~0x80000000) | 0x50000000
        ex_style = old_ex_style & ~0x00040000  # remove WS_EX_APPWINDOW
        try:
            self._set_style(handle, -16, style)
            self._set_style(handle, -20, ex_style)
            self._set_parent(handle, host)
            self.resize_docked(editor, host, frame_changed=True)
            self.api.RedrawWindow(handle, None, None, 0x0185)
        except OSError:
            self.detach(editor)
            raise

    def _set_style(self, hwnd, index, style):
        ctypes.set_last_error(0)
        if not self.set_window_long(hwnd, index, style) and ctypes.get_last_error():
            raise OSError("Windows 拒绝更新 Xournal++ 窗口样式。")

    def _set_parent(self, hwnd, parent):
        ctypes.set_last_error(0)
        if not self.api.SetParent(hwnd, wintypes.HWND(parent)) and ctypes.get_last_error():
            raise OSError("Windows 拒绝更新 Xournal++ 的父窗口。")
        if parent and int(self.api.GetParent(hwnd) or 0) != parent:
            raise OSError("无法确认 Xournal++ 的父窗口。")

    def resize_docked(self, editor, host, *, frame_changed=False):
        if editor not in self.docked or not self.api.IsWindow(wintypes.HWND(editor)):
            return
        rect = wintypes.RECT()
        if not self.api.GetClientRect(wintypes.HWND(host), ctypes.byref(rect)):
            raise OSError("无法读取 Qt 草稿区尺寸。")
        flags = 0x0050 | (0x0020 if frame_changed else 0)
        if not self.api.SetWindowPos(wintypes.HWND(editor), None, 0, 0, rect.right, rect.bottom, flags):
            raise OSError("无法调整停靠的 Xournal++ 窗口尺寸。")

    def keep_docked_aligned(self, editor, host):
        editor_rect, host_rect = wintypes.RECT(), wintypes.RECT()
        if not self.api.IsWindowVisible(host):
            return
        if (not self.api.GetWindowRect(editor, ctypes.byref(editor_rect)) or
                not self.api.GetWindowRect(host, ctypes.byref(host_rect))):
            raise OSError("无法读取停靠窗口的位置。")
        if bytes(editor_rect) != bytes(host_rect) or not self.api.IsWindowVisible(editor):
            self.resize_docked(editor, host, frame_changed=True)

    def detach(self, editor):
        editor = int(editor)
        previous = self.docked.get(editor)
        if previous is None or not self.api.IsWindow(wintypes.HWND(editor)):
            self.docked.pop(editor, None)
            return
        old_parent, old_style, old_ex_style, rect = previous
        handle = wintypes.HWND(editor)
        self._set_parent(handle, old_parent)
        self._set_style(handle, -16, old_style)
        self._set_style(handle, -20, old_ex_style)
        if int(self.api.GetParent(handle) or 0) != old_parent:
            raise OSError("无法确认 Xournal++ 已恢复为独立窗口。")
        x, y, width, height = rect
        if not self.api.SetWindowPos(handle, None, x, y, width, height, 0x0074):
            raise OSError("无法恢复 Xournal++ 原生窗口尺寸。")
        self.docked.pop(editor, None)

    def is_window(self, editor):
        return bool(self.api.IsWindow(wintypes.HWND(int(editor))))
