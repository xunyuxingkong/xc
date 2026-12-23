"""Unified engineering check entry point (minimal version).

    python -m engineering.cli check quick   # validate + contract snapshot
    python -m engineering.cli doctor        # interpreter/deps/tools/paths

This layer only orchestrates existing scripts and reports the environment;
it re-implements no business判断 (validation, contract, scoring stay in
scripts/ and the product tests).

Exit codes: 0 = pass, 1 = a required check failed (doctor: FAIL present,
or WARN present under --strict), 2 = usage error (argparse).
"""
import argparse
import importlib
import importlib.metadata
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PACKAGE = Path("snapshots/contracts/g1-d1-r7")
# (distribution, import name, required) — desktop deps stay optional here.
DEPENDENCIES = (("PyYAML", "yaml", True), ("jsonschema", "jsonschema", True),
                ("PySide6", "PySide6", False))
REQUIRED_PATHS = ("scripts/validate.py", "scripts/contract_package.py",
                  "knowledge", "questions", "schemas", str(CONTRACT_PACKAGE))


def quick_commands(root):
    """Existing checks, in order; no判断 logic duplicated here."""
    return [
        ("validate", [sys.executable, str(root / "scripts/validate.py")]),
        ("contract", [sys.executable, str(root / "scripts/contract_package.py"),
                      "verify", "--package", str(root / CONTRACT_PACKAGE),
                      "--root", str(root)]),
    ]


def check_quick(root=ROOT, runner=subprocess.run):
    """Run validate + contract verify; return 0 only if both pass."""
    root = Path(root)
    failed = []
    for name, command in quick_commands(root):
        print(f"> [{name}] {subprocess.list2cmdline(command)}", flush=True)
        if not Path(command[1]).is_file():
            print(f"FAIL [{name}] 入口不存在：{command[1]}")
            failed.append(name)
            continue
        completed = runner(command, cwd=root,
                           env=dict(os.environ, PYTHONUTF8="1"))
        print(f"{'PASS' if completed.returncode == 0 else 'FAIL'} "
              f"[{name}] exit={completed.returncode}")
        if completed.returncode:
            failed.append(name)
    print("check quick: " + ("FAIL " + ", ".join(failed) if failed else "PASS"))
    return 1 if failed else 0


def doctor(root=ROOT, strict=False, which=shutil.which,
           import_module=importlib.import_module):
    """Report interpreter, dependencies, external tools and repo paths.

    Required items FAIL; optional items (desktop deps, external tools,
    PYTHONUTF8) WARN. Returns 1 on any FAIL, or on WARN under --strict.
    """
    root = Path(root)
    rows = []  # (level, item, detail) level in PASS/WARN/FAIL

    version = sys.version_info
    rows.append(("PASS" if version >= (3, 9) else "FAIL", "python",
                 f"{platform.python_version()} ({sys.executable})"))
    rows.append(("PASS", "platform", platform.platform()))
    rows.append(("PASS" if os.environ.get("PYTHONUTF8") == "1" else "WARN",
                 "PYTHONUTF8", os.environ.get("PYTHONUTF8") or "未设置（Windows 中文建议 =1）"))
    for distribution, module, required in DEPENDENCIES:
        try:
            import_module(module)
        except ImportError as error:
            rows.append(("FAIL" if required else "WARN", distribution,
                         f"未安装（{'必需' if required else '桌面可选'}）：{error}"))
        else:
            try:
                found = importlib.metadata.version(distribution)
            except importlib.metadata.PackageNotFoundError:
                found = "已安装"
            rows.append(("PASS", distribution, found))
    for tool, hint in (("git", "版本核对"), ("xournalpp", "真实草稿导出检查")):
        found = which(tool)
        rows.append(("PASS" if found else "WARN", tool,
                     found or f"未找到（{hint}时需要）"))
    for relative in REQUIRED_PATHS:
        present = (root / relative).exists()
        rows.append(("PASS" if present else "FAIL", relative,
                     "存在" if present else f"缺失（root={root}）"))
    rows.append(("PASS" if root.is_dir() else "FAIL", "root", str(root)))

    for level, item, detail in rows:
        print(f"{level:4} {item}: {detail}")
    failed = [item for level, item, _ in rows if level == "FAIL"]
    warned = [item for level, item, _ in rows if level == "WARN"]
    print("doctor: " + (f"FAIL {', '.join(failed)}" if failed else
                        f"PASS（WARN: {', '.join(warned) or '无'}）"))
    return 1 if failed or (strict and warned) else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="engineering.cli", description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="仓库根目录（默认本包所在仓库；隔离副本检查时指定）")
    subparsers = parser.add_subparsers(dest="command", required=True)
    check = subparsers.add_parser("check", help="运行检查组")
    check.add_argument("profile", choices=("quick", "matrix", "architecture", "baseline"),
                       help="quick=validate+契约；matrix=XC-H01~H10；architecture=依赖检查")
    doctor_parser = subparsers.add_parser("doctor", help="环境检查")
    doctor_parser.add_argument("--strict", action="store_true",
                               help="WARN 也返回非零")
    acc = subparsers.add_parser("acceptance", help="Windows 实机验收记录")
    acc_sub = acc.add_subparsers(dest="acc_command", required=True)
    init = acc_sub.add_parser("init", help="按清单生成全 NOT_RUN 记录模板")
    init.add_argument("--baseline", required=True)
    init.add_argument("--date", required=True)
    init.add_argument("--output", type=Path, required=True)
    verify = acc_sub.add_parser("verify", help="校验记录完整性与结论一致")
    verify.add_argument("record", type=Path)
    pub = subparsers.add_parser("publication", help="正式发布资格只读核查")
    pub_sub = pub.add_subparsers(dest="pub_command", required=True)
    pub_check = pub_sub.add_parser("check", help="按题族规格核发布条件")
    pub_check.add_argument("--family", type=Path, required=True,
                           help="题族规格 JSON（见 engineering/families/）")
    pub_check.add_argument("--data-root", type=Path, required=True,
                           help="正式资料根（只读，不改内容）")
    pub_check.add_argument("--post-publication", action="store_true",
                           help="发布后模式：保留题密封解析已授权导入，不判密封 FAIL")
    pub_check.add_argument("--json", action="store_true",
                           help="输出 xc-engineering-result-v1 JSON")
    args = parser.parse_args(argv)
    if args.command == "check":
        if args.profile == "matrix":
            from engineering.checks import run_matrix
            return run_matrix(args.root)
        if args.profile == "baseline":
            import json
            from engineering.results import make_result, dump
            base=json.loads((args.root/"engineering/baselines/quality.json").read_text(encoding="utf-8"))
            items=[{"id":"matrix_pass","status":"PASS" if base["matrix_scenarios_pass"]>=10 else "FAIL","detail":str(base["matrix_scenarios_pass"])},
                   {"id":"architecture_violations","status":"PASS" if base["architecture_violations"]==0 else "FAIL"}]
            result=make_result("baseline",items); print(dump(result))
            return 1 if result["status"]=="FAIL" else 0
        if args.profile == "architecture":
            from engineering.checks import check_architecture
            return check_architecture(args.root)
        return check_quick(args.root)
    if args.command == "acceptance":
        from engineering.acceptance import checklist_items, render_record, verify_record
        items = checklist_items(args.root)
        if args.acc_command == "init":
            args.output.write_text(render_record(items, args.baseline, args.date), encoding="utf-8")
            print(f"acceptance init: {len(items)} 项全 NOT_RUN -> {args.output}")
            return 0
        ok, problems, counts = verify_record(args.record.read_text(encoding="utf-8"), items)
        print(f"acceptance verify: {'PASS' if ok else 'FAIL'} {counts}")
        for problem in problems: print(" -", problem)
        return 0 if ok else 1
    if args.command == "publication":
        from engineering.publication import run as publication_run
        return publication_run(args.family, args.data_root, args.json, args.post_publication)
    return doctor(args.root, strict=args.strict)


if __name__ == "__main__":
    raise SystemExit(main())
