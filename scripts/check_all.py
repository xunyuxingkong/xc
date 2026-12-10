"""Run repository checks and report unavailable integration dependencies."""
import argparse
import importlib.util
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

from catalog import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("unit", "desktop", "windows-e2e"):
        parser.add_argument("--" + option, action="store_true")
    parser.add_argument("--strict", action="store_true", help="请求的检查被跳过时返回非零")
    flags = parser.parse_args()
    default = not (flags.unit or flags.desktop or flags.windows_e2e)
    commands = []
    skipped = []
    if flags.unit or default:
        commands += [
            [sys.executable, "scripts/validate.py"],
            [sys.executable, "-m", "unittest", "discover", "-s", "tests/data", "-v"],
            [sys.executable, "-m", "unittest", "discover", "-s", "tests/math", "-v"],
        ]
        if flags.strict:
            from draft_store import find_xournalpp
            if find_xournalpp() is None:
                skipped.append("真实草稿导出检查需要 Xournal++")
    if flags.windows_e2e:
        skipped.append("Windows 全量手工验收（真实输入法、Xournal++ 停靠、干净系统安装）")
    failed = []
    with TemporaryDirectory(prefix="xc-check-") as data:
        if flags.desktop or flags.windows_e2e:
            if importlib.util.find_spec("PySide6") is None:
                skipped.append("Qt 窗口检查需要 requirements-desktop.txt")
            else:
                commands.append([sys.executable, "-m", "unittest", "discover", "-s", "tests/desktop", "-v"])
                commands.append([sys.executable, "-m", "xc", "--smoke", "--data-dir", data])
        for command in commands:
            print("> " + subprocess.list2cmdline(command), flush=True)
            completed = subprocess.run(command, cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"))
            if completed.returncode:
                failed.append((command, completed.returncode))
    for command, code in failed:
        print(f"FAILED ({code}): {subprocess.list2cmdline(command)}")
    for item in skipped:
        print(f"SKIPPED: {item}")
    return 1 if failed or (flags.strict and skipped) else 0


if __name__ == "__main__":
    raise SystemExit(main())
