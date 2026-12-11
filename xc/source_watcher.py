"""Debounced notifications for the source files used by the local index."""
import logging
import os
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal


class SourceWatcher(QObject):
    changed = Signal()

    def __init__(self, root, parent=None, debounce_ms=750):
        super().__init__(parent)
        self.root = Path(root).resolve()
        self.watcher = QFileSystemWatcher(self)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(debounce_ms)
        self.debounce.timeout.connect(self._deliver)
        self.watcher.fileChanged.connect(self._schedule)
        self.watcher.directoryChanged.connect(self._schedule)
        self.rearm()

    def _paths(self):
        directories = {str(self.root)}
        files = set()
        for name in ("knowledge", "questions", "schemas"):
            base = self.root / name
            if not base.is_dir() or base.is_symlink():
                continue
            for current, children, names in os.walk(base, followlinks=False):
                folder = Path(current)
                children[:] = [child for child in children
                               if not child.startswith(".")
                               and not (name == "knowledge" and child == "private")
                               and not (folder / child).is_symlink()]
                directories.add(str(folder))
                for filename in names:
                    path = folder / filename
                    if path.is_symlink():
                        continue
                    if name in {"knowledge", "questions"} and (base / "assets") in path.parents:
                        files.add(str(path))
                    elif path.suffix.lower() in {".md", ".yaml", ".json", ".jsonl"}:
                        files.add(str(path))
        return directories | files

    def rearm(self):
        wanted = self._paths()
        current = set(self.watcher.directories()) | set(self.watcher.files())
        removed = current - wanted
        added = wanted - current
        if removed:
            self.watcher.removePaths(sorted(removed))
        if added:
            failed = self.watcher.addPaths(sorted(added))
            if failed:
                logging.warning("无法监听 %d 个资料路径；将依靠定期扫描兜底", len(failed))

    def _schedule(self, _path):
        self.debounce.start()

    def _deliver(self):
        self.rearm()
        self.changed.emit()

    def stop(self):
        self.debounce.stop()
        self.watcher.blockSignals(True)
        paths = self.watcher.directories() + self.watcher.files()
        if paths:
            self.watcher.removePaths(paths)
