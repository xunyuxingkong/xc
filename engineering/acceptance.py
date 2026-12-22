"""Windows 实机验收清单自动化：从清单生成记录模板并校验填写结果。

只解析 docs/maintenance/windows-acceptance-checklist.md 的 ID 表，
不执行实机操作、不推断状态：模板默认全 NOT_RUN，校验只查
完整性/状态合法/结论与逐项一致。实机 PASS 必须由人在 Windows
上逐项填写证据后才成立。
"""
import re
from pathlib import Path

STATUSES = ("PASS", "FAIL", "NOT_RUN", "BLOCKED")
ID_RE = re.compile(r"\|\s*(WIN-[A-Z]+-\d+)\s*\|\s*([^|]+?)\s*\|")
ROW_RE = re.compile(r"\|\s*(WIN-[A-Z]+-\d+)\s*\|\s*([A-Z_]+)\s*\|([^|]*)\|([^|]*)\|")


def parse_checklist(text):
    """[(id, title)] in checklist order, deduped."""
    seen, items = set(), []
    for match in ID_RE.finditer(text):
        if match.group(1) not in seen:
            seen.add(match.group(1))
            items.append((match.group(1), match.group(2).strip()))
    return items


def render_record(items, baseline, date):
    lines = [f"# Windows 实机验收记录 {date}", "",
             f"- 基线提交：{baseline}（含/不含未提交改动：待填）",
             "- 环境：Windows <版本> / Python <版本> / PySide6 <版本> /",
             "  Xournal++ <版本> / Obsidian <版本> / 分辨率与缩放 <…>",
             "- 验收人：<…>；用户库备份 SHA256：<…>", "",
             "| ID | 状态 | 证据（截图/日志） | 说明 |",
             "|---|---|---|---|"]
    lines += [f"| {i} | NOT_RUN | — | {t}；未执行 |" for i, t in items]
    lines += ["", "结论：NOT_RUN（任一关键项 FAIL/BLOCKED 不得记 PASS；"
              "NOT_RUN 项逐项列明）", ""]
    return "\n".join(lines)


def verify_record(text, items):
    """Return (ok, problems, counts). Conclusion must match rows."""
    expected = [i for i, _ in items]
    rows = {m.group(1): m.group(2) for m in ROW_RE.finditer(text)}
    problems = []
    for item_id in expected:
        if item_id not in rows:
            problems.append(f"缺项 {item_id}")
        elif rows[item_id] not in STATUSES:
            problems.append(f"{item_id} 状态非法 {rows[item_id]}")
    for item_id in rows:
        if item_id not in expected:
            problems.append(f"多余项 {item_id}")
    counts = {s: sum(1 for v in rows.values() if v == s) for s in STATUSES}
    conclusion = re.search(r"结论：(PASS|FAIL|NOT_RUN|BLOCKED)", text)
    if not conclusion:
        problems.append("缺结论行")
    else:
        want = ("FAIL" if counts["FAIL"] else
                "BLOCKED" if counts["BLOCKED"] else
                "NOT_RUN" if counts["NOT_RUN"] else "PASS")
        if conclusion.group(1) != want:
            problems.append(f"结论 {conclusion.group(1)} 与逐项应为 {want} 不一致")
    return not problems, problems, counts


def checklist_items(root):
    path = Path(root) / "docs/maintenance/windows-acceptance-checklist.md"
    return parse_checklist(path.read_text(encoding="utf-8"))
