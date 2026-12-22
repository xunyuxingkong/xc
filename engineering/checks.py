"""XC-H regression matrix and architecture dependency check.

Matrix maps each XC-H01..H10 scenario (harness plan section 5) to the
existing product tests that cover it; this layer only orchestrates and
reports PASS/FAIL/NOT_RUN per scenario, it re-implements no判定 logic.
Architecture check builds the static import graph with ast and enforces
docs/architecture/DEPENDENCIES.md: service layer must not depend on Qt
panels, engineering must not import product business modules, and no
import cycles among xc modules. Known legacy exceptions are listed
explicitly and reported separately, never auto-refreshed.
"""
import ast
import os
import subprocess
import sys
from pathlib import Path

# scenario -> (title, [test modules]) ; empty list = NOT_RUN (no auto cover)
MATRIX = {
    "XC-H01": ("提示后统计隔离", ["tests.data.test_p0_credibility",
                                   "tests.data.test_statistics"]),
    "XC-H02": ("反馈后阶段标记", ["tests.data.test_selection_session"]),
    "XC-H03": ("模考锁定", ["tests.data.test_p0_02_exam_lock",
                             "tests.data.test_p0_remaining"]),
    "XC-H04": ("多解关联", ["tests.data.test_p0_03_04",
                             "tests.data.test_v521_s1"]),
    "XC-H05": ("未见题族排除", ["tests.data.test_v521_s1",
                                 "tests.data.test_p0_credibility"]),
    "XC-H06": ("重复题不虚增", ["tests.data.test_v521_s1",
                                 "tests.data.test_five_questions"]),
    "XC-H07": ("题面完整性与计时", ["tests.data.test_p0_05_timing",
                                     "tests.desktop.test_method_panel"]),
    "XC-H08": ("跨资料根隔离", ["tests.data.test_p0_remaining",
                                 "tests.data.test_knowledge_links"]),
    "XC-H09": ("内容证据不伪造", ["tests.math.test_learning_boundaries",
                                   "tests.data.test_validate"]),
    "XC-H10": ("完整迁移路径", ["tests.data.test_s1_lrn_demo",
                                 "tests.data.test_five_questions"]),
}

# Legacy exceptions: (module, imported) pairs allowed but reported.
# xc/learning UI-adjacent modules legitimately use Qt (handbook/workbench
# panels live under learning/); service modules must stay Qt-free.
QT_ALLOWED_PREFIXES = ("xc/learning/demos/",)
QT_ALLOWED_FILES = {"xc/learning/comparison.py", "xc/learning/handbook.py",
                    "xc/learning/outline.py", "xc/learning/recall.py",
                    "xc/learning/workbench.py"}
SERVICE_DIRS = ("xc/learning",)
SERVICE_FILES = ("xc/training.py", "xc/exams.py", "xc/repository.py",
                 "xc/projections.py", "xc/learning_metrics.py")


def run_matrix(root, runner=subprocess.run, only=None):
    root = Path(root)
    results = {}
    for code, (title, modules) in MATRIX.items():
        if only and code not in only:
            continue
        if not modules:
            results[code] = "NOT_RUN"
            print(f"NOT_RUN {code} {title}（无自动覆盖）")
            continue
        command = [sys.executable, "-m", "unittest", *modules]
        print(f"> {code} {title}: {' '.join(modules)}", flush=True)
        done = runner(command, cwd=root,
                      env=dict(os.environ, PYTHONUTF8="1",
                               QT_QPA_PLATFORM="offscreen",
                               QTWEBENGINE_DISABLE_SANDBOX="1"))
        results[code] = "PASS" if done.returncode == 0 else "FAIL"
        print(f"{results[code]} {code} exit={done.returncode}")
    failed = [c for c, r in results.items() if r == "FAIL"]
    print("check matrix: " + ("FAIL " + ", ".join(failed) if failed else
          f"PASS（{sum(r=='PASS' for r in results.values())} PASS / "
          f"{sum(r=='NOT_RUN' for r in results.values())} NOT_RUN）"))
    return 1 if failed else 0


def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def check_architecture(root):
    root = Path(root)
    violations, exceptions = [], []
    graph = {}
    for path in sorted((root / "xc").rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        module = rel[:-3].replace("/", ".").removesuffix(".__init__")
        imports = _imports(path)
        graph[module] = {i for i in imports
                         if i == "xc" or i.startswith("xc.")}
        is_service = (rel in SERVICE_FILES or
                      any(rel.startswith(d + "/") for d in SERVICE_DIRS))
        if is_service and any(i.startswith("PySide6") for i in imports):
            if rel in QT_ALLOWED_FILES or rel.startswith(QT_ALLOWED_PREFIXES):
                exceptions.append(f"{rel} 使用 Qt（存量例外，UI 相邻模块）")
            else:
                violations.append(f"{rel} 服务层依赖 Qt")
        if is_service and any("panel" in i for i in graph[module]):
            violations.append(f"{rel} 服务层反向依赖界面面板")
    for path in sorted((root / "engineering").rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if any(i == "xc" or i.startswith("xc.") for i in _imports(path)):
            violations.append(f"{rel} 工程层导入产品业务模块")
    # cycle detection (DFS, report each back-edge once)
    state, stack = {}, []

    def visit(node):
        state[node] = 1
        stack.append(node)
        for nxt in sorted(graph.get(node, ())):
            # resolve to longest known module prefix
            target = nxt
            while target and target not in graph:
                target = target.rpartition(".")[0]
            if not target:
                continue
            if state.get(target) == 1:
                cycle = " -> ".join(stack[stack.index(target):] + [target])
                violations.append(f"循环依赖：{cycle}")
            elif state.get(target, 0) == 0:
                visit(target)
        stack.pop()
        state[node] = 2

    for module in sorted(graph):
        if state.get(module, 0) == 0:
            visit(module)
    for item in exceptions:
        print(f"EXCEPTION {item}")
    for item in sorted(set(violations)):
        print(f"FAIL {item}")
    print("check architecture: " +
          (f"FAIL {len(set(violations))} 项" if violations else
           f"PASS（存量例外 {len(exceptions)} 项分列）"))
    return 1 if violations else 0
