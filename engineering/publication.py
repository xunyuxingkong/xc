"""正式发布资格只读核查：按题族规格核对发布前条件，输出清单。

只读：不写数据根、不改状态、不提升草稿。核查对象由族规格 JSON
声明（question_ids 为非保留题、retained_ids 为保留未见题、
strategy_ids、expected 期望计数）。保留题密封时 retained_ids 可
为空，此时密封项记 NOT_RUN 而不是猜测题号。

输出逐项 PASS/FAIL/NOT_RUN；人工七维审核与发布授权无法由本工具
判定，恒为 NOT_RUN，因此工具 PASS 只表示机器可核条件齐备，
不等于可发布。结果只含计数与题号，不含题干/选项/答案/解析正文。

数据根布局（正式根）：questions/**/*.jsonl（题目，含 imported/）、
questions/analyses/*.jsonl、questions/strategy_links/*.jsonl、
knowledge/learning/strategies/<strategy_id>.yaml。
"""
import json
from pathlib import Path

STATUSES = ("PASS", "FAIL", "NOT_RUN")
DEFAULT_SOLUTION_KEYS = ("SOL-SRC", "SOL-STD", "SOL-FAST")


def load_spec(path):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    spec.setdefault("question_ids", [])
    spec.setdefault("retained_ids", [])
    spec.setdefault("strategy_ids", [])
    expected = spec.setdefault("expected", {})
    expected.setdefault("questions", len(spec["question_ids"])
                        + len(spec["retained_ids"]))
    expected.setdefault("retained", len(spec["retained_ids"]))
    expected.setdefault("solution_keys", list(DEFAULT_SOLUTION_KEYS))
    expected.setdefault("min_preferred", 1)
    expected.setdefault("min_rejected", 1)
    return spec


def _jsonl_rows(directory):
    """Yield parsed rows from *.jsonl under directory (read-only)."""
    directory = Path(directory)
    if not directory.is_dir():
        return
    for path in sorted(directory.rglob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                yield json.loads(line)


def _item(item_id, status, detail):
    return {"id": item_id, "status": status, "detail": detail}


def check_family(spec, data_root, post_publication=False):
    """Return (overall, items). overall in PASS/FAIL/NOT_RUN."""
    items = []
    questions = list(spec["question_ids"])
    retained = list(spec["retained_ids"])
    expected = spec["expected"]
    root = Path(data_root) if data_root else None

    # 1 规格完整性：唯一、保留与非保留不重叠、计数与期望一致
    problems = []
    if len(set(questions)) != len(questions):
        problems.append("question_ids 有重复")
    if len(set(retained)) != len(retained):
        problems.append("retained_ids 有重复")
    if set(questions) & set(retained):
        problems.append("保留题与非保留题重叠")
    if len(questions) + max(len(retained), expected["retained"]) \
            != expected["questions"]:
        problems.append(
            f"题数 {len(questions)}+保留{expected['retained']}"
            f" != 期望 {expected['questions']}")
    if not spec["strategy_ids"]:
        problems.append("未声明 strategy_ids")
    items.append(_item("spec_complete", "FAIL" if problems else "PASS",
                       "；".join(problems) or
                       f"非保留 {len(questions)} 题、保留期望 "
                       f"{expected['retained']} 题、策略 "
                       f"{len(spec['strategy_ids'])} 个"))

    # 数据根不可用时其余机器项一律 NOT_RUN，不猜测
    if root is None or not (root / "questions").is_dir():
        for item_id in ("questions_present", "question_status",
                        "analyses_complete", "analyses_status",
                        "links_present", "strategy_present",
                        "retained_sealed"):
            items.append(_item(item_id, "NOT_RUN",
                               f"数据根不可用：{data_root}"))
        items.append(_human_review_item())
        return _overall(items), items

    wanted = set(questions) | set(retained)
    found = {}
    for row in _jsonl_rows(root / "questions"):
        # analyses/strategy_links 子目录行无 stem/module 字段，靠 id 命中过滤
        if row.get("id") in wanted and "status" in row \
                and "module" in row:
            found[row["id"]] = row.get("status")
    analyses = {}
    for row in _jsonl_rows(root / "questions" / "analyses"):
        if row.get("question_id") in wanted:
            analyses.setdefault(row["question_id"], []).append(row)
    links = [row for row in _jsonl_rows(root / "questions" / "strategy_links")
             if row.get("strategy_id") in set(spec["strategy_ids"])]

    # 2 题目齐全（保留题 ID 未提供时只核非保留并注明）
    missing = [q for q in questions if q not in found]
    if missing:
        items.append(_item("questions_present", "FAIL",
                           f"缺 {len(missing)} 题：{', '.join(missing)}"))
    elif expected["retained"] and not retained:
        items.append(_item("questions_present", "NOT_RUN",
                           f"非保留 {len(questions)} 题齐全；保留 "
                           f"{expected['retained']} 题 ID 密封未提供，未核"))
    else:
        items.append(_item("questions_present", "PASS",
                           f"{len(found)}/{len(wanted)} 题齐全"))

    # 3 题目状态：发布前应为 draft（或已 published），deprecated 不合格
    bad = {q: s for q, s in found.items()
           if s not in ("draft", "verified", "published")}
    counts = {}
    for status in found.values():
        counts[status] = counts.get(status, 0) + 1
    items.append(_item("question_status",
                       "FAIL" if bad or not found else "PASS",
                       f"状态计数 {counts}" +
                       (f"；不合格 {bad}" if bad else "")))

    # 4 解析齐全：发布前每道非保留题；发布后含保留题（密封三解已导入）
    want_keys = list(expected["solution_keys"])
    incomplete = []
    for q in (questions + retained if post_publication else questions):
        keys = [r.get("solution_key") for r in analyses.get(q, [])]
        if sorted(keys) != sorted(want_keys):
            incomplete.append(f"{q} 有 {sorted(keys)}")
    items.append(_item("analyses_complete",
                       "FAIL" if incomplete else "PASS",
                       "；".join(incomplete) or
                       f"{len(questions) + (len(retained) if post_publication else 0)} 题 × {len(want_keys)} 条解析齐全"
                       f"（{', '.join(want_keys)}）"))

    # 5 解析状态：无 deprecated
    a_counts = {}
    for rows in analyses.values():
        for row in rows:
            a_counts[row.get("status")] = a_counts.get(row.get("status"), 0) + 1
    items.append(_item("analyses_status",
                       "FAIL" if a_counts.get("deprecated") else "PASS",
                       f"解析状态计数 {a_counts}"))

    # 6 策略链接：preferred/rejected 达下限且 role 与 applicability 一致
    preferred = [r for r in links if r.get("role") == "preferred"]
    rejected = [r for r in links if r.get("role") == "rejected"]
    inconsistent = [r["id"] for r in links
                    if (r.get("role") == "preferred")
                    != (r.get("applicability") == "applicable")
                    and r.get("role") in ("preferred", "rejected")]
    link_problems = []
    if len(preferred) < expected["min_preferred"]:
        link_problems.append(f"preferred {len(preferred)} < "
                             f"{expected['min_preferred']}")
    if len(rejected) < expected["min_rejected"]:
        link_problems.append(f"rejected {len(rejected)} < "
                             f"{expected['min_rejected']}")
    if inconsistent:
        link_problems.append(f"role/applicability 不一致 {inconsistent}")
    items.append(_item("links_present",
                       "FAIL" if link_problems else "PASS",
                       "；".join(link_problems) or
                       f"links {len(links)}（preferred {len(preferred)} / "
                       f"rejected {len(rejected)}）"))

    # 7 策略文件存在
    strategy_dir = root / "knowledge" / "learning" / "strategies"
    missing_strategies = [s for s in spec["strategy_ids"]
                          if not (strategy_dir / f"{s}.yaml").is_file()]
    items.append(_item("strategy_present",
                       "FAIL" if missing_strategies else "PASS",
                       f"缺策略文件 {missing_strategies}"
                       if missing_strategies else
                       f"策略文件 {len(spec['strategy_ids'])} 个齐全"))

    # 8 保留密封：发布前保留题不得有解析/链接；发布后模式下密封三解
    # 经授权导入属预期，不再 FAIL，改为核保留题解析齐全。
    if post_publication and retained:
        ok = all(sorted(r.get("solution_key") for r in analyses.get(q, []))
                 == sorted(want_keys) for q in retained)
        items.append(_item("retained_sealed", "PASS" if ok else "FAIL",
                           f"发布后模式：保留 {len(retained)} 题密封解析"
                           + ("齐全（授权导入，预期）" if ok else "不齐全")))
    elif expected["retained"] and not retained:
        items.append(_item("retained_sealed", "NOT_RUN",
                           "保留题 ID 密封未提供，无法核密封；"
                           "密封审核时以 retained_ids 补齐后重跑"))
    else:
        leaked = [q for q in retained if analyses.get(q)]
        linked = sorted({r["question_id"] for r in links} & set(retained))
        items.append(_item("retained_sealed",
                           "FAIL" if leaked or linked else "PASS",
                           f"保留 {len(retained)} 题无解析、无本族链接"
                           if not leaked and not linked else
                           f"保留题已有解析 {leaked}、已被链接 {linked}"))

    items.append(_human_review_item())
    return _overall(items), items


def _human_review_item():
    return _item("human_review_and_authorization", "NOT_RUN",
                 "人工七维审核与发布授权未由本工具判定；"
                 "机器项全 PASS 也不等于可发布")


def _overall(items):
    statuses = {item["status"] for item in items}
    if "FAIL" in statuses:
        return "FAIL"
    if "NOT_RUN" in statuses:
        return "NOT_RUN"
    return "PASS"


def render(spec, data_root, overall, items):
    lines = [f"# 发布资格核查 {spec.get('family_id', '?')} "
             f"{spec.get('title', '')}".rstrip(),
             f"- 数据根：{data_root}（只读核查，未改任何内容）",
             f"- 结论：{overall}", "",
             "| 项 | 状态 | 说明 |", "|---|---|---|"]
    lines += [f"| {i['id']} | {i['status']} | {i['detail']} |"
              for i in items]
    counts = {s: sum(1 for i in items if i["status"] == s)
              for s in STATUSES}
    lines += ["", f"计数：PASS {counts['PASS']} / FAIL {counts['FAIL']} / "
              f"NOT_RUN {counts['NOT_RUN']}（共 {len(items)} 项）", ""]
    return "\n".join(lines)


def run(spec_path, data_root, as_json=False, post_publication=False):
    """CLI 入口：0=PASS，1=FAIL，3=NOT_RUN（未就绪）。"""
    spec = load_spec(spec_path)
    overall, items = check_family(spec, data_root, post_publication)
    if as_json:
        print(json.dumps(
            {"schema": "xc-engineering-result-v1",
             "check": "publication", "status": overall, "items": items,
             "summary": {s.lower(): sum(1 for i in items
                                         if i["status"] == s)
                         for s in STATUSES}},
            ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(render(spec, data_root, overall, items))
    return {"PASS": 0, "FAIL": 1, "NOT_RUN": 3}[overall]
