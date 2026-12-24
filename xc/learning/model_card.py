"""Model-card aggregation for v5.1 A5-02 (read-only, no fabricated fields).

P0-1 (S1 review): strategy relations are classified from the link
record returned by ``Repository.question_strategies`` ({"link", "strategy"}),
checking question revision and strategy visibility.  Unverified,
missing-strategy, and stale-revision relations are separate buckets,
never counted as rejected.  Associated question count and per-mode
practice counts are reported separately, with blocked reasons
(draft permission, exam lock, missing material, ungradable,
unreviewed label, no verified strategy).
"""
from ..projections import is_gradable, question_family_key
from .exercises import question_materials
from .recognition import label_status, pool_allowed
from .structure_comparison import classify_rows, comparison_markdown, structure_comparison

PILOT_NODES = ("QR-RAT-01-007", "VR-SEN-02-002", "VR-LEX-01-001", "DA-RATE-01-001")
BUCKETS = ("applicable", "rejected", "unknown", "missing", "stale")


def _material_missing(repo, question, *, drafts):
    try:
        group, materials = question_materials(repo, question, drafts=drafts)
    except (KeyError, TypeError, AttributeError):
        return True
    if question.get("group_id") and not group:
        return True
    if any(item is None for item in materials.values()):
        return True
    asset_path = getattr(repo, "asset_path", None)
    if asset_path:
        for identifier in question.get("assets", ()):
            try:
                if not asset_path(identifier):
                    return True
            except (OSError, ValueError, KeyError):
                return True
    return False


def model_card(repo, node_id, *, drafts=False, can_practice=None, training=None):
    node = repo.get("node", node_id, drafts=drafts)
    if not node:
        return None
    meta, learning = node["meta"], node["meta"].get("learning", {})
    associated_ids = list(dict.fromkeys(meta.get("question_ids", [])))
    questions, seen, blocked = [], set(), {}
    def block(reason):
        blocked[reason] = blocked.get(reason, 0) + 1
    for qid in associated_ids:
        question = repo.get("question", qid, drafts=drafts)
        if not question:
            # Classify the block without exposing draft content.
            hidden = repo.get("question", qid, drafts=True)
            block("draft_permission" if hidden else "missing_question")
            continue
        if (qid, question.get("revision")) in seen:
            continue
        seen.add((qid, question.get("revision")))
        questions.append(question)
    locked = {q["id"] for q in questions if can_practice is not None and not can_practice(q["id"])}
    # Reserved questions are never demonstrations or listed faces on
    # a model card: display records exposure and would burn unseen
    # eligibility. They stay countable as blocked, never revealable.
    reserved = {q["id"] for q in questions if not pool_allowed(
        repo.with_family(q) if hasattr(repo, "with_family") else q)}
    revealable = [q for q in questions if q["id"] not in locked and q["id"] not in reserved]
    buckets = {name: [] for name in BUCKETS}
    rows_by_question = {}
    buckets_by_question = {}
    for question in questions:
        rows = repo.question_strategies(question["id"], drafts=drafts)
        rows_by_question[question["id"]] = rows
        # P0-03/P0-04: classify the question's relations together, so a
        # conflicting preferred/rejected pair counts as unknown on both
        # sides instead of one applicable plus one rejected.
        verdicts = classify_rows(rows, question)
        buckets_by_question[question["id"]] = verdicts
        if question["id"] not in locked:
            for row, bucket in zip(rows, verdicts):
                buckets[bucket].append(row)
    practice = {"recognition": 0, "selection": 0, "solving": 0}
    for question in questions:
        reasons = []
        if question.get("status") != "published" and not drafts:
            reasons.append("draft_permission")
        if question["id"] in locked:
            reasons.append("exam_locked")
        if question["id"] in reserved:
            reasons.append("reserved")
        if _material_missing(repo, question, drafts=drafts):
            reasons.append("missing_material")
        if not is_gradable(question):
            reasons.append("ungradable")
        if label_status(question) is None:
            reasons.append("label_unreviewed")
        has_strategy = "applicable" in buckets_by_question[question["id"]]
        if not has_strategy:
            reasons.append("no_verified_strategy")
        for reason in reasons:
            block(reason)
        base = not {"draft_permission", "exam_locked", "missing_material", "reserved"} & set(reasons)
        if base and "label_unreviewed" not in reasons and "ungradable" not in reasons:
            practice["recognition"] += 1
            if has_strategy:
                practice["selection"] += 1
        if base and "ungradable" not in reasons:
            practice["solving"] += 1
    comparison = structure_comparison(repo, meta, revealable, rows_by_question, drafts=drafts,
                                      can_reveal=can_practice)
    example_ids = comparison["demonstration_ids"]
    examples = [q for qid in example_ids for q in revealable if q["id"] == qid]
    if training is not None:
        # Step 2: displayed demonstrations are exposures, kept out of
        # every unseen set. Count-only callers pass no training.
        for question in examples:
            training.record_exposure(
                question["id"], revision=question.get("revision", 1),
                source="demonstration",
                root_id=getattr(repo, "root_id", None),
                family_key=question_family_key(question))
    gaps = [name for name, ok in (("识别信号", learning.get("signals")),
            ("必要条件", learning.get("conditions")), ("第一步", learning.get("first_step")),
            ("换法信号", learning.get("switch_signals")), ("关联真题", questions),
            ("已核适用策略", buckets["applicable"])) if not ok]
    gaps.extend(comparison["gaps"])
    return {"node_id": node_id, "title": meta["title"], "module": meta["module"],
            "signals": learning.get("signals", []), "conditions": learning.get("conditions", []),
            "first_step": learning.get("first_step", ""), "switch_signals": learning.get("switch_signals", []),
            "questions": revealable, "examples": examples,
            "section_anchors": learning.get("section_anchors", {}),
            "strategies": buckets["applicable"], "excluded": buckets["rejected"],
            "unknown": buckets["unknown"], "missing": buckets["missing"],
            "stale": buckets["stale"],
            "strategy_counts": {name: len(buckets[name]) for name in BUCKETS},
            "comparison": comparison,
            "related": list(dict.fromkeys(sum(repo.links(node_id, drafts=drafts), []))),
            "associated_count": len(associated_ids), "visible_count": len(questions),
            "practice_counts": practice, "practice_count": practice["solving"],
            "blocked_counts": blocked, "gaps": gaps}


def card_markdown(card, *, include_four=True):
    def lines(title, items, anchor=None):
        body = "\n".join("- " + str(i) for i in items)
        if not body and anchor:
            body = f"见教材章节「{anchor}」。尚未形成独立速览。"
        return f"## {title}\n\n{body}" if body else ""
    anchors = card.get("section_anchors", {})
    counts = card["strategy_counts"]
    practice = card["practice_counts"]
    reason_labels = {
        "draft_permission": "审核权限", "missing_question": "题目缺失", "exam_locked": "模考锁定",
        "missing_material": "材料缺失", "ungradable": "不可评分", "label_unreviewed": "分类待核",
        "no_verified_strategy": "无已核适用策略",
    }
    blocked = "；".join(f"{reason_labels.get(name, name)} {count}"
                       for name, count in sorted(card["blocked_counts"].items()))
    # The handbook renders the four questions as native cards on the first
    # screen, so it can omit them here and keep comparison + counts only.
    four = [lines("怎么认", card["signals"], anchors.get("recognition")),
        lines("先查什么", card["conditions"], anchors.get("conditions")),
        lines("第一步", [card["first_step"]] if card["first_step"] else [], anchors.get("shortcut")),
        lines("何时换法", card["switch_signals"], anchors.get("boundary"))] if include_four else []
    sections = [*four,
        "## 对照两例（共同结构）\n\n" + comparison_markdown(card["comparison"]),
        (f"关联题 {card['associated_count']} · 权限可见 {card['visible_count']} · "
         f"可练 辨型 {practice['recognition']} / 选法 {practice['selection']} / "
         f"作答 {practice['solving']}"
         + (f" · 环节限制：{blocked}" if blocked else "")
         + f"\n策略关系 已核适用 {counts['applicable']} · 已核拒绝 {counts['rejected']} · "
           f"未核 {counts['unknown']} · 缺策略 {counts['missing']} · 过期修订 {counts['stale']}"
         + (" · 模考锁定关系已隐藏" if card["blocked_counts"].get("exam_locked") else ""))]
    # Keep incomplete cards readable; gaps remain explicit without four empty sections.
    return "\n\n".join(section for section in sections if section)
