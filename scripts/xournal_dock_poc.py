"""Test hosting a dedicated, disposable Xournal++ draft window in Qt on Windows."""
import ctypes
import argparse
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path
from time import monotonic

from draft_store import ROOT, DraftStore, find_xournalpp, xournal_recovery_file


def main():
    if sys.platform != "win32":
        raise SystemExit("该停靠预研仅适用于 Windows。")
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QWindow
    from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QMainWindow, QSplitter, QWidget

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data/integration/xournal-docking')
    args = parser.parse_args()
    recovery = xournal_recovery_file()
    if recovery:
        raise SystemExit(f"检测到 Xournal++ 紧急恢复文件，请先自行处理：{recovery}")
    base = args.data_dir.resolve()
    executable = find_xournalpp()
    if not executable:
        raise SystemExit("未找到 Xournal++。")
    store = DraftStore(base / "drafts", base / "previews", executable)
    draft = store.ensure("Q-DOCK-TEST-000001")
    process = subprocess.Popen([str(executable), str(draft)], cwd=executable.parent)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND

    def find():
        handles = []

        @callback_type
        def collect(hwnd, parameter):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == process.pid and user32.IsWindowVisible(hwnd):
                title = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(hwnd, title, len(title))
                if draft.name in title.value:
                    handles.append(hwnd)
            return True

        user32.EnumWindows(collect, 0)
        return handles[0] if len(handles) == 1 else None

    app = QApplication([])
    window = QMainWindow()
    window.setWindowTitle("xc · Xournal++ 停靠预研")
    window.resize(1180, 760)
    split = QSplitter()
    answer = QLineEdit()
    answer.setPlaceholderText("这里是 Qt 作答输入框，用于验证两侧焦点互换")
    split.addWidget(answer)
    status = QLabel("正在等待独立测试草稿窗口…")
    split.addWidget(status)
    window.setCentralWidget(split)
    window.show()
    start = monotonic()
    foreign = None

    def attach():
        nonlocal foreign
        hwnd = find()
        if not hwnd:
            if monotonic() - start < 12 and process.poll() is None:
                QTimer.singleShot(150, attach)
            else:
                status.setText("未找到测试进程的唯一窗口；保留 Xournal++ 原生窗口。")
            return
        foreign = QWindow.fromWinId(hwnd)
        if foreign is None:
            status.setText("此环境不支持外部窗口停靠。")
            return
        container = QWidget.createWindowContainer(foreign)
        split.replaceWidget(1, container)
        status.hide()
        split.setSizes([330, 850])
        QTimer.singleShot(300, lambda: print(f"原生子窗口复核: {bool(user32.GetParent(hwnd))}", flush=True))

    def detach():
        if foreign is not None:
            foreign.setParent(None)

    app.aboutToQuit.connect(detach)
    QTimer.singleShot(200, attach)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
