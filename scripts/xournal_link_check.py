"""实机校验：客户端草稿链路的 L1（Xournal++ 原生编辑 + 预览）与 L2（并排）。

步骤：
1. 打开一道题，触发「用 Xournal++ 编辑」，确认原生窗口出现（L1 原生编辑）；
2. 正常关闭该窗口，然后向 .xopp 追加 <stroke> 与 <text>，模拟 Xournal++ 的保存动作。
   本环境无法取得前台焦点（SetForegroundWindow 被系统拒绝），鼠标/键盘注入对
   Xournal++ 无效，因此这里不注入真实输入，而是直接写文件模拟保存；
3. 等待客户端的 3 秒轮询自动重渲染预览，确认预览图被 Xournal++ 命令行导出覆盖，
   且画面里的深色像素比保存前明显增加（L1 预览刷新）；
4. 触发「并排打开」，确认客户端与 Xournal++ 各占一半屏幕（L2）。

L3（把原生窗口停靠进客户端）不在此脚本范围内，结论见
docs/decisions/0005-obsidian-xournal-linkage.md。

注意：第 2 步会改写草稿文件。脚本默认拒绝改写已有笔迹的草稿，需要加 --force。

用法：py -3.9 scripts/xournal_link_check.py --root <资料根目录> --data-dir <数据目录>
"""
import argparse
import ctypes
import gzip
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication  # noqa: E402

from xc.desktop import ROLE, MainWindow  # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [CALLBACK, wintypes.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

# 与 Xournal++ 1.3.8 实际写出的格式一致（见 data/integration/xournal/drafts 里的样例）。
STROKE = '<stroke tool="pen" color="#3333ccff" width="1.41" capStyle="round">{points}</stroke>'
TEXT = '<text font="Sans" size="12" x="{x}" y="{y}" color="#000000ff">{body}</text>'
SIMULATED = (
    STROKE.format(points="120 120 700 420"),
    STROKE.format(points="120 160 700 460"),
    TEXT.format(x=140, y=220, body="L1 simulated save"),
)


def find_window(pid, draft_name):
    matches = []

    @CALLBACK
    def collect(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, len(title))
            if title.value.lstrip("* ").startswith(draft_name):
                matches.append(hwnd)
        return True

    user32.EnumWindows(collect, 0)
    return matches[0] if len(matches) == 1 else None


def rect_of(hwnd):
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)


def read_document(path):
    try:
        with gzip.open(path, "rb") as stream:
            return stream.read(32 * 1024 * 1024).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError):
        return ""


def counts(path):
    document = read_document(path)
    return len(re.findall(r"<stroke", document)), len(re.findall(r"<text", document))


def dark_pixels(png_path):
    """统计预览图里明显深色的像素数，用来证明导出画面真的画出了新增笔迹。"""
    from PIL import Image

    with Image.open(png_path) as image:
        grey = image.convert("L")
        histogram = grey.histogram()
    return sum(histogram[:100])


def simulate_save(path, payload):
    """把笔迹与文字写进第一页的 layer，等价于 Xournal++ 保存了一次。"""
    document = read_document(path)
    if not document:
        raise OSError(f"无法读取草稿：{path}")
    joined = "".join(payload)
    if "<layer/>" in document:
        document = document.replace("<layer/>", f"<layer>{joined}</layer>", 1)
    else:
        index = document.find("</layer>")
        if index < 0:
            raise OSError("草稿缺少 layer 节点，无法模拟保存")
        document = document[:index] + joined + document[index:]
    data = gzip.compress(document.encode("utf-8"), mtime=0)
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        output.write(data)
    os.replace(temporary, path)


def clear_recovery():
    """清掉上次异常退出留下的紧急保存，避免 Xournal++ 弹出阻塞画布的恢复对话框。"""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return False
    path = Path(base) / "Xournal++" / "emergencysave.xopp"
    if path.is_file():
        path.unlink()
        return True
    return False


def close_gracefully(process, hwnd):
    """先发 WM_CLOSE 让 Xournal++ 正常退出，避免强杀再次产生紧急保存文件。"""
    if hwnd:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
    for _ in range(40):
        if process.poll() is not None:
            return True
        time.sleep(0.25)
    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    return False


def pump(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.05)


def wait_for(app, predicate, attempts=80, step=0.25):
    for _ in range(attempts):
        pump(app, step)
        value = predicate()
        if value:
            return value
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--question-id")
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--force", action="store_true", help="允许改写已有笔迹的草稿")
    args = parser.parse_args()

    root = args.root.resolve()
    data = args.data_dir.resolve()
    data.mkdir(parents=True, exist_ok=True)

    app = QApplication([])
    window = MainWindow(root, data)
    window.show()
    if not wait_for(app, lambda: window.revision, attempts=200, step=0.1):
        print("失败：资料索引未建立")
        return 2

    window.tabs.setCurrentWidget(window.practice)  # 预览轮询只在练习页可见时工作
    window.drafts.setChecked(True)
    pump(app, 0.3)
    window.practice.reload()
    pump(app, 0.3)

    practice = window.practice
    item = None
    for index in range(practice.questions.count()):
        candidate = practice.questions.item(index)
        if not args.question_id or candidate.data(ROLE) == args.question_id:
            item = candidate
            break
    if item is None:
        print("失败：没有可用题目")
        return 2
    practice.open_question(item)
    pump(app, 0.5)
    question_id = practice.question["id"]
    draft = practice.scratch.path(question_id)
    preview = practice.scratch.preview_path(question_id, 1)
    print(f"题目：{question_id}｜草稿：{draft}")

    # 先渲染一次基线预览，后面用深色像素增量判断「保存后预览确实变了」。
    practice.render_page()
    wait_for(app, lambda: practice.draft_job is None and preview.is_file(), attempts=60)
    if not preview.is_file():
        print("失败：基线预览未生成（Xournal++ 命令行导出不可用）")
        return 1
    baseline_dark = dark_pixels(preview)
    baseline_strokes, baseline_texts = counts(draft)
    print(f"基线：笔画={baseline_strokes} 文字={baseline_texts}｜预览深色像素={baseline_dark}")
    if (baseline_strokes or baseline_texts) and not args.force:
        print("拒绝：草稿已有内容，模拟保存会覆盖用户笔迹。请换用集成数据目录或加 --force。")
        return 2

    # ---- L1：原生编辑窗口 ----
    print(f"已清理上次异常退出的恢复文件：{clear_recovery()}")
    practice.open_editor(False)
    process = wait_for(app, lambda: practice.editors.get(question_id), attempts=80)
    if not process or process.poll() is not None:
        print("失败：未能启动 Xournal++")
        return 1
    editor = wait_for(app, lambda: find_window(process.pid, draft.name), attempts=40)
    if not editor:
        print("失败：未找到 Xournal++ 窗口")
        return 1
    print(f"L1 原生编辑窗口已出现：hwnd={editor} 矩形={rect_of(editor)}")
    if args.screenshot:
        from PIL import ImageGrab

        left, top, width, height = rect_of(editor)
        ImageGrab.grab(bbox=(left, top, left + width, top + height)).save(
            str(args.screenshot.with_name("editor-native.png")))
    closed = close_gracefully(process, editor)
    print(f"   原生窗口正常关闭：{closed}（关闭后才会模拟保存，避免被 Xournal++ 覆盖）")

    # ---- L1：模拟保存 -> 预览自动刷新 ----
    before_mtime = preview.stat().st_mtime_ns
    simulate_save(draft, SIMULATED)
    after_strokes, after_texts = counts(draft)
    print(f"模拟保存（写入 1 条文字 + 2 条笔画）：笔画 {baseline_strokes} -> {after_strokes}，"
          f"文字 {baseline_texts} -> {after_texts}")
    refreshed = wait_for(
        app,
        lambda: preview.is_file() and preview.stat().st_mtime_ns > before_mtime,
        attempts=80, step=0.25)
    if not refreshed:
        print(f"失败：预览未在 20 秒内刷新｜状态：{practice.draft_status.text()}")
        return 1
    pump(app, 0.5)
    after_dark = dark_pixels(preview)
    pixmap = practice.preview.pixmap()
    preview_shown = pixmap is not None and not pixmap.isNull()
    print(f"L1 预览已自动刷新：True｜深色像素 {baseline_dark} -> {after_dark}"
          f"｜客户端已显示预览：{preview_shown}")
    print(f"   状态：{practice.draft_status.text()}")
    ink_grew = after_dark - baseline_dark >= 200
    print(f"   导出画面包含新增笔迹：{ink_grew}")

    # ---- L2：并排 ----
    practice.open_editor(True)
    process = wait_for(app, lambda: (practice.editors.get(question_id)
                                     and practice.editors[question_id].poll() is None
                                     and practice.editors[question_id]), attempts=80)
    if not process:
        print("失败：并排时未能重新启动 Xournal++")
        return 1
    editor = wait_for(app, lambda: find_window(process.pid, draft.name), attempts=40)
    if not editor:
        print("失败：并排时未找到 Xournal++ 窗口")
        return 1
    wait_for(app, lambda: "并排" in practice.draft_status.text(), attempts=60)
    client_rect = rect_of(int(window.winId()))
    editor_rect = rect_of(editor)
    screen_width = user32.GetSystemMetrics(0)
    print(f"L2 状态：{practice.draft_status.text()}")
    print(f"   客户端矩形={client_rect}｜Xournal++ 矩形={editor_rect}｜屏幕宽={screen_width}")
    side_by_side = (client_rect[0] < screen_width // 2 and editor_rect[0] >= screen_width // 2 - 40
                    and abs(client_rect[2] - editor_rect[2]) <= 60)
    print(f"   并排成立：{side_by_side}")

    if args.screenshot:
        window.grab().save(str(args.screenshot))
    closed = close_gracefully(process, editor)
    print(f"Xournal++ 正常退出：{closed}")
    window.close()
    pump(app, 0.3)
    return 0 if (preview_shown and ink_grew and side_by_side) else 1


if __name__ == "__main__":
    raise SystemExit(main())
