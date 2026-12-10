"""Start the standalone desktop application."""
import argparse
import logging
import os
import sqlite3
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="行测研习室桌面客户端")
    parser.add_argument("--root", type=Path, help="资料项目根目录")
    parser.add_argument("--data-dir", type=Path, help="索引和个人数据目录")
    parser.add_argument("--smoke", action="store_true", help="独立窗口自动检查")
    parser.add_argument("--screenshot", type=Path, help="独立窗口检查时保存截图")
    args = parser.parse_args()
    if sys.platform == "win32":
        # Xournal++/GTK uses system DPI awareness. Matching it avoids the DPI reset
        # Windows otherwise applies to the editor when it becomes a child HWND.
        os.environ.setdefault("QT_QPA_PLATFORM", "windows:dpiawareness=1")
    root = (args.root or Path.cwd()).resolve()
    def valid(path):
        return (path / "knowledge/taxonomy.yaml").is_file() and (path / "schemas").is_dir()

    if not valid(root):
        if args.root or args.smoke:
            parser.error("请从项目根目录启动，或用 --root 指定现有资料根目录。")
        from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
        app = QApplication([])
        folder = QFileDialog.getExistingDirectory(None, "选择资料目录（含 knowledge 和 schemas）")
        if not folder:
            return 0
        root = Path(folder).resolve()
        if not valid(root):
            QMessageBox.warning(None, "资料目录无效", "选择的目录需要包含 knowledge/taxonomy.yaml 和 schemas。")
            return 2
    data = (args.data_dir or root / "data").resolve()
    try:
        from .desktop import run
    except ImportError as error:
        parser.exit(2, f"无法启动桌面窗口：{error}。请安装 requirements-desktop.txt。\n")
    try:
        data.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=data / "desktop.log", level=logging.INFO, encoding="utf-8",
                            format="%(asctime)s %(levelname)s %(message)s")
        return run(root, data, args.smoke, args.screenshot)
    except (OSError, ValueError, sqlite3.Error) as error:
        message = f"无法启动或升级本地数据：{error}\n请检查资料目录和数据目录的权限及完整性，保留原数据库。"
        print(message, file=sys.stderr)
        if not args.smoke:
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance() or QApplication([])
            QMessageBox.critical(None, "启动失败", message)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
