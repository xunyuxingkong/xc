"""Run repository checks and report unavailable integration dependencies."""
import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from catalog import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("unit", "integration", "desktop", "windows-e2e"):
        parser.add_argument("--" + option, action="store_true")
    flags = parser.parse_args()
    default = not any(vars(flags).values())
    commands = []
    if flags.unit or default:
        commands += [
            [sys.executable, "scripts/validate.py"],
            [sys.executable, "-m", "unittest", "discover", "-s", "tests/data", "-v"],
            [sys.executable, "-m", "unittest", "discover", "-s", "tests/math", "-v"],
        ]
        if shutil.which("node"):
            commands.append(["node", "tests/frontend/smoke.js"])
        else:
            print("SKIPPED: 前端 smoke 需要 Node.js")
    if flags.integration or flags.windows_e2e:
        commands.append([sys.executable, "-m", "unittest", "discover", "-s", "tests/server", "-v"])
        if shutil.which("node"):
            commands.append(["node", "tests/frontend/practice.browser.js"])
        else:
            print("SKIPPED: 旧网页浏览器回归需要 Node.js")
    if flags.windows_e2e:
        print("SKIPPED: Windows 全量手工验收（真实输入法、Xournal++ 停靠、干净系统安装）")
    failed = []
    with TemporaryDirectory(prefix="xc-check-") as data:
        if flags.desktop or flags.windows_e2e:
            if importlib.util.find_spec("PySide6") is None:
                print("SKIPPED: Qt 窗口检查需要 requirements-desktop.txt")
            else:
                commands.append([sys.executable, "-m", "xc", "--smoke", "--data-dir", data])
        for command in commands:
            print("> " + subprocess.list2cmdline(command), flush=True)
            completed = subprocess.run(command, cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"))
            if completed.returncode:
                failed.append((command, completed.returncode))
    for command, code in failed:
        print(f"FAILED ({code}): {subprocess.list2cmdline(command)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
