"""Debounced notifications for the source files used by the local index."""
import logging
import os
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

_SUFFIXES = {".md", ".yaml", ".json", ".jsonl"}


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
        # scandir recursion instead of os.walk + Path per file: rearm runs
        # on the UI thread, and the walk/Path/symlink-stat version cost
        # ~0.6s at ~10k source files, freezing clicks every cycle.
        # DirEntry type checks reuse the directory listing where the OS
        # provides it. Semantics are unchanged: hidden and symlinked
        # directories are not descended, knowledge/private is excluded,
        # asset files are watched whatever their suffix, other files only
        # for the source suffixes, symlinked files are skipped.
        paths = {str(self.root)}
        for name in ("knowledge", "questions", "schemas"):
            base = self.root / name
            if base.is_symlink() or not base.is_dir():
                continue
            self._scan(str(base), name, False, paths)
        return paths

    def _scan(self, folder, top, in_assets, paths):
        paths.add(folder)
        try:
            with os.scandir(folder) as entries:
                children = list(entries)
        except OSError:
            return
        for entry in children:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name.startswith(".") or entry.is_symlink():
                        continue
                    if top == "knowledge" and entry.name == "private":
                        continue
                    self._scan(entry.path, top,
                               in_assets or (top in ("knowledge", "questions")
                                             and entry.name == "assets"
                                             and Path(folder) == self.root / top),
                               paths)
                elif not entry.is_symlink():
                    if in_assets or os.path.splitext(entry.name)[1].lower() in _SUFFIXES:
                        paths.add(entry.path)
            except OSError:
                continue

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
