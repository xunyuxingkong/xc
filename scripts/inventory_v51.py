"""A5-01 (v5.1 S0) read-only inventory.

Counts, per module/model, what exists on disk, what a user can see, and what
is actually usable for training (recognition / grading / verified strategy
evidence), with a separate counter for every unavailability reason.

Read-only: never writes to the inspected root.  Output is counts and IDs
only -- never stems, options, answers or analysis bodies.

Usage:
    python scripts/inventory_v51.py [--root DIR] [--format json|markdown|both]
                                    [--seed N]
"""
import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:  # Reuse the exact recognition label rule the client applies.
    from xc.learning.recognition import label_status
except Exception:  # pragma: no cover - standalone copy of the same rule
    def label_status(question):
        if question.get("status") in {"published", "verified"}:
            return "reviewed"
        if question.get("status") == "draft" and (question.get("source") or {}).get("type") == "original":
            return "draft_original"
        return None

MODULES = ("political_theory", "general_knowledge", "verbal_reasoning",
           "quantitative", "logical_reasoning", "data_analysis")
RECORD_DIRS = {"material", "group", "paper", "profile", "asset",
               "occurrence", "analyses", "strategy_links"}
REASONS = ("draft_permission", "unclassified", "label_unreviewed",
           "stale_revision", "not_gradable", "missing_material",
           "duplicate_family", "exam_lock", "unknown")


def _jsonl(path):
    rows = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return rows
    for line in text.splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def _front_matter(path):
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    if not text.startswith("---"):
        return {}
    parts = text.split("\n---", 1)
    try:
        data = yaml.safe_load(parts[0].lstrip("-").strip("\n")) or {}
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def load_root(root):
    root = Path(root)
    taxonomy = {}
    tax_path = root / "knowledge" / "taxonomy.yaml"
    if tax_path.is_file():
        taxonomy = yaml.safe_load(tax_path.read_text(encoding="utf-8")) or {}

    nodes = {}          # node_id -> meta (from node markdown files)
    for module in MODULES:
        folder = root / "knowledge" / module
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*.md")):
            meta = _front_matter(path)
            if meta.get("id"):
                nodes[meta["id"]] = meta

    strategies, variations = {}, {}
    for kind, store in (("strategies", strategies), ("variations", variations)):
        folder = root / "knowledge" / "learning" / kind
        if folder.is_dir():
            for path in sorted(folder.glob("*.yaml")):
                try:
                    item = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                except yaml.YAMLError:
                    continue
                if isinstance(item, dict) and item.get("id"):
                    store[item["id"]] = item

    records = defaultdict(dict)   # kind -> id -> record
    questions_dir = root / "questions"
    if questions_dir.is_dir():
        for path in sorted(questions_dir.rglob("*.jsonl")):
            parts = path.relative_to(questions_dir).parts
            kind = parts[0] if parts and parts[0] in RECORD_DIRS else "question"
            kind = {"analyses": "analysis", "strategy_links": "strategy_link"}.get(kind, kind)
            for row in _jsonl(path):
                if isinstance(row, dict) and row.get("id"):
                    records[kind][row["id"]] = row
    return taxonomy, nodes, strategies, variations, records


def _signals(meta):
    learning = meta.get("learning") or {}
    signals = learning.get("signals") if isinstance(learning, dict) else None
    if signals is None:
        signals = meta.get("signals")
    return [s for s in (signals or []) if isinstance(s, str) and s.strip()]


def inventory(root, *, seed=20261218):
    root = Path(root)
    taxonomy, nodes, strategies, variations, records = load_root(root)
    questions = records.get("question", {})
    occurrences = records.get("occurrence", {})
    papers = records.get("paper", {})
    materials = records.get("material", {})
    groups = records.get("group", {})
    assets = records.get("asset", {})
    analyses = records.get("analysis", {})
    links = list(records.get("strategy_link", {}).values())

    # Taxonomy: module -> category -> model -> node ids
    model_of, module_of_node, models = {}, {}, {}
    for module in taxonomy.get("modules", []) or []:
        for category in module.get("categories", []) or []:
            for model in category.get("models", []) or []:
                models[model["id"]] = {"module": module["id"], "category": category["id"],
                                       "name": model.get("name"), "nodes": []}
                for node in model.get("nodes", []) or []:
                    model_of[node["id"]] = model["id"]
                    module_of_node[node["id"]] = module["id"]
                    models[model["id"]]["nodes"].append(node["id"])

    # Strategy evidence at the question's *current* revision.
    applicable, excluded, stale_links = defaultdict(set), defaultdict(set), 0
    for link in links:
        question = questions.get(link.get("question_id"))
        if question is None or link.get("question_revision") != question.get("revision", 1):
            stale_links += 1
            continue
        if link.get("verification") != "verified":
            continue
        if link.get("applicability") == "applicable":
            applicable[question["id"]].add(link.get("strategy_id"))
        elif link.get("applicability") == "inapplicable":
            excluded[question["id"]].add(link.get("strategy_id"))

    # Duplicate families: same question in several papers, or shared content hash.
    papers_of = defaultdict(set)
    for occ in occurrences.values():
        if occ.get("question_id"):
            papers_of[occ["question_id"]].add(occ.get("paper_id"))
    hash_groups = defaultdict(set)
    for qid, q in questions.items():
        digest = q.get("content_hash")
        if not digest:
            stem = (q.get("stem") or "").strip()
            digest = hashlib.sha256(stem.encode("utf-8")).hexdigest() if stem else None
        if digest:
            hash_groups[digest].add(qid)
    duplicate_ids = {qid for group in hash_groups.values() if len(group) > 1 for qid in group}
    multi_paper_ids = {qid for qid, ps in papers_of.items() if len(ps) > 1}

    def reasons_for(q):
        reasons = []
        if q.get("status") == "draft":
            reasons.append("draft_permission")
        if q.get("classification_status") == "unclassified" or not q.get("primary_node_id"):
            reasons.append("unclassified")
        if label_status(q) is None:
            reasons.append("label_unreviewed")
        if q.get("answer_status", "provided") != "provided" or not q.get("correct_answer"):
            reasons.append("not_gradable")
        missing = [m for m in q.get("material_ids", []) if m not in materials]
        missing += [a for a in q.get("assets", []) if assets and a not in assets]
        if q.get("group_id") and q["group_id"] not in groups:
            missing.append(q["group_id"])
        if missing:
            reasons.append("missing_material")
        if q["id"] in duplicate_ids or q["id"] in multi_paper_ids:
            reasons.append("duplicate_family")
        return reasons

    per_question = {}
    for qid, q in questions.items():
        gradable = q.get("answer_status", "provided") == "provided" and bool(q.get("correct_answer"))
        recognisable = bool(label_status(q) and gradable and q.get("primary_node_id")
                            and q["primary_node_id"] in nodes)
        per_question[qid] = {
            "module": q.get("module"), "status": q.get("status"),
            "source_type": (q.get("source") or {}).get("type"),
            "primary_node_id": q.get("primary_node_id"),
            "gradable": gradable, "recognisable": recognisable,
            "visible": q.get("status") in {"published", "verified"},
            "visible_with_drafts": q.get("status") in {"published", "verified", "draft"},
            "applicable_strategies": sorted(s for s in applicable.get(qid, ()) if s),
            "excluded_strategies": sorted(s for s in excluded.get(qid, ()) if s),
            "reasons": reasons_for(q),
        }

    reason_counts = Counter()
    for info in per_question.values():
        if not info["recognisable"]:
            reason_counts.update(info["reasons"] or ["unknown"])
    # Reasons that cannot be decided from files alone.
    reason_counts["exam_lock"] = 0
    reason_counts["stale_revision"] = stale_links

    def bucket(qids):
        infos = [per_question[q] for q in qids if q in per_question]
        return {
            "questions": len(infos),
            "with_primary_node": sum(1 for i in infos if i["primary_node_id"]),
            "gradable": sum(1 for i in infos if i["gradable"]),
            "recognisable": sum(1 for i in infos if i["recognisable"]),
            "visible": sum(1 for i in infos if i["visible"]),
            "visible_with_drafts": sum(1 for i in infos if i["visible_with_drafts"]),
            "with_applicable_strategy": sum(1 for i in infos if i["applicable_strategies"]),
            "with_two_applicable_strategies": sum(1 for i in infos if len(i["applicable_strategies"]) >= 2),
            "with_exclusion_evidence": sum(1 for i in infos if i["excluded_strategies"]),
        }

    by_module, by_model = {}, {}
    for module in MODULES:
        qids = [qid for qid, q in questions.items() if q.get("module") == module]
        module_nodes = [n for n, m in nodes.items() if m.get("module") == module]
        by_module[module] = {
            "nodes": len(module_nodes),
            "nodes_with_signals": sum(1 for n in module_nodes if _signals(nodes[n])),
            "signals": sum(len(_signals(nodes[n])) for n in module_nodes),
            "models": sum(1 for m in models.values() if m["module"] == module),
            **bucket(qids),
        }
    for model_id, model in sorted(models.items()):
        node_ids = set(model["nodes"])
        qids = [qid for qid, q in questions.items() if q.get("primary_node_id") in node_ids]
        by_model[model_id] = {
            "module": model["module"], "name": model["name"],
            "nodes": len(node_ids),
            "nodes_with_signals": sum(1 for n in node_ids if n in nodes and _signals(nodes[n])),
            **bucket(qids),
        }

    # Independent (answerable) variation members: question members only.
    variation_stats = {"groups": len(variations), "question_members": 0,
                       "node_members": 0, "groups_with_two_questions": 0}
    for var in variations.values():
        members = var.get("members", []) or []
        q_members = [m for m in members if m.get("kind") == "question"]
        variation_stats["question_members"] += len(q_members)
        variation_stats["node_members"] += len(members) - len(q_members)
        if len({m.get("id") for m in q_members}) >= 2:
            variation_stats["groups_with_two_questions"] += 1

    analysis_questions = {a.get("question_id") for a in analyses.values()}
    totals = {
        "papers": len(papers), "occurrences": len(occurrences),
        "questions": len(questions),
        "exam_questions": sum(1 for q in questions.values()
                              if (q.get("source") or {}).get("type") == "exam"),
        "exam_with_primary_node": sum(1 for q in questions.values()
                                      if (q.get("source") or {}).get("type") == "exam"
                                      and q.get("primary_node_id")),
        "exam_recognisable": sum(1 for qid, q in questions.items()
                                 if (q.get("source") or {}).get("type") == "exam"
                                 and per_question[qid]["recognisable"]),
        "nodes": len(nodes),
        "nodes_with_signals": sum(1 for m in nodes.values() if _signals(m)),
        "signals": sum(len(_signals(m)) for m in nodes.values()),
        "models": len(models),
        "methods_questions": sum(1 for q in questions.values() if q.get("method_ids")),
        "analyses": len(analyses),
        "analysis_questions": len(analysis_questions & set(questions)),
        "strategies": len(strategies),
        "strategy_links": len(links),
        "verified_applicable_links": sum(len(v) for v in applicable.values()),
        "verified_inapplicable_links": sum(len(v) for v in excluded.values()),
        "stale_revision_links": stale_links,
        "materials": len(materials), "groups": len(groups), "assets": len(assets),
        **bucket(list(questions)),
        "variations": variation_stats,
        "duplicate_family_questions": len(duplicate_ids | multi_paper_ids),
        "unavailable_reasons": {r: int(reason_counts.get(r, 0)) for r in REASONS},
        "unavailable_questions_dedup": sum(1 for i in per_question.values() if not i["recognisable"]),
        "unknowns": {
            "exam_lock": "unknown_without_active_exam_session",
            "exposure_family": "unknown_without_user_records",
        },
    }
    return {"root_role": "inspected_root", "seed": seed, "totals": totals,
            "by_module": by_module, "by_model": by_model}


def render_markdown(report, title="A5-01 只读盘点"):
    t = report["totals"]
    lines = [f"# {title}", "",
             f"- 卷 {t['papers']}，题位 {t['occurrences']}，独立题 {t['questions']}"
             f"（真题 {t['exam_questions']}），带主节点 {t['with_primary_node']}",
             f"- 节点 {t['nodes']}（有识别信号 {t['nodes_with_signals']}，信号 {t['signals']} 条），模型 {t['models']}",
             f"- 可判分 {t['gradable']}，可辨型（正式） {t['recognisable']}，"
             f"用户可见 {t['visible']}，含草稿可见 {t['visible_with_drafts']}",
             f"- 解析 {t['analyses']} 条覆盖 {t['analysis_questions']} 题；策略 {t['strategies']}，"
             f"已核适用关系 {t['verified_applicable_links']}，已核不适用 {t['verified_inapplicable_links']}，"
             f"过期修订关系 {t['stale_revision_links']}",
             f"- 同题两种已核适用策略 {t['with_two_applicable_strategies']} 题；"
             f"变式组 {t['variations']['groups']}（可作答成员 {t['variations']['question_members']}，"
             f"节点成员 {t['variations']['node_members']}，两题以上组 {t['variations']['groups_with_two_questions']}）",
             "", "## 不可用原因（可重叠，去重题数 "
             f"{t['unavailable_questions_dedup']}）", "",
             "| 原因 | 题数 |", "|---|---:|"]
    for reason, count in t["unavailable_reasons"].items():
        lines.append(f"| {reason} | {count} |")
    lines += ["", "## 按模块", "",
              "| 模块 | 节点 | 有信号节点 | 模型 | 题 | 带主节点 | 可判分 | 可辨型 | 已核适用题 | 排除证据题 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for module, row in report["by_module"].items():
        lines.append(f"| {module} | {row['nodes']} | {row['nodes_with_signals']} | {row['models']} | "
                     f"{row['questions']} | {row['with_primary_node']} | {row['gradable']} | "
                     f"{row['recognisable']} | {row['with_applicable_strategy']} | {row['with_exclusion_evidence']} |")
    lines += ["", "考试锁与曝光题族无法从文件判定，记为未知，不计入可用。"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT), help="资料根（默认仓库根）")
    parser.add_argument("--format", choices=("json", "markdown", "both"), default="both")
    parser.add_argument("--seed", type=int, default=20261218)
    args = parser.parse_args(argv)
    report = inventory(args.root, seed=args.seed)
    if args.format in ("markdown", "both"):
        print(render_markdown(report))
    if args.format in ("json", "both"):
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
