"""实机校验：客户端「在 Obsidian 中打开」链路。

在真实 Obsidian 已运行时启动客户端窗口，选中一条当前未在 Obsidian 打开的知识，
触发打开按钮，再检查是否出现对应笔记窗口与状态栏提示。

用法：
    python scripts/obsidian_link_check.py --root <资料根目录> --data-dir <数据目录>
    python scripts/obsidian_link_check.py --root <资料根目录> --data-dir <数据目录> --expect refuse
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication  # noqa: E402

from xc.desktop import MainWindow  # noqa: E402
from xc.obsidian import note_is_open  # noqa: E402


def pump(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.05)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--expect", choices=("open", "refuse"), default="open")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()

    root = args.root.resolve()
    data = args.data_dir.resolve()
    data.mkdir(parents=True, exist_ok=True)

    app = QApplication([])
    window = MainWindow(root, data)
    window.show()
    for _ in range(200):
        pump(app, 0.1)
        if window.revision:
            break
    if not window.revision:
        print("失败：资料索引未建立")
        return 2

    messages = []
    window.statusBar().messageChanged.connect(messages.append)

    window.drafts.setChecked(True)
    pump(app, 0.3)
    window.knowledge.reload()
    pump(app, 0.3)

    candidates = [item["meta"]["id"] for item in window.repo.search("node", drafts=True, limit=-1)]
    chosen = None
    for identifier in candidates:
        path = window.repo.obsidian_path(identifier, drafts=True)
        if path and not note_is_open(path.stem):
            chosen = identifier
            break
    if not chosen:
        print("失败：没有可用于测试的未打开知识节点")
        return 2
    window.knowledge.current = chosen
    path = window.repo.obsidian_path(chosen, drafts=True)
    print(f"选中节点：{chosen} -> {path}")

    window.knowledge.open_obsidian()
    opened = False
    for _ in range(60):
        pump(app, 0.25)
        if note_is_open(path.stem):
            opened = True
            break
    pump(app, 1.5)
    if args.screenshot:
        window.grab().save(str(args.screenshot))
    window.close()
    pump(app, 0.2)

    related = [text for text in messages if path.stem in text or "未在 Obsidian" in text]
    print(f"期望：{args.expect}｜实际打开：{opened}")
    for text in related:
        print(f"  状态栏：{text}")

    if args.expect == "open":
        return 0 if opened and any("已在 Obsidian 打开" in text for text in related) else 1
    return 0 if not opened and any("未在 Obsidian 中打开" in text for text in related) else 1


if __name__ == "__main__":
    raise SystemExit(main())
