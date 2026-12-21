"""P0-2 (S1 review): two-question comparison that explains common structure.

A pair is chosen only from verified-applicable teaching relations
(strategy links) at each question's current revision, preferring
different question families (different primary node, source type, or
matched-condition set).  Everything shown comes from registered data:
link matched conditions, strategy conditions/steps/exclusions/
counterexamples, node formula variables, node-link reasons, and
variation changed-conditions.  Missing evidence is listed as a gap;
nothing is inferred from the stems.  Demonstration questions are
recorded so they can be kept out of any unseen set.
"""


def _unique(items):
    return list(dict.fromkeys(str(item).strip() for item in items if str(item).strip()))


def classify_link(link, question, strategy):
    """One strategy relation bucket; unknown/missing/stale never = rejected.

    This is the shared P0-04 verdict for every entry point.  Only a
    verified, internally consistent relation earns a conclusion:
    ``preferred``/``alternative`` + ``applicable`` is applicable and
    ``rejected`` + ``inapplicable`` is rejected.  Disputed or unverified
    relations, and contradictory role/applicability pairs (for example a
    preferred relation marked inapplicable), stay ``unknown`` -- they are
    neither judged wrong nor recommended.
    """
    if link.get("question_revision") != question.get("revision", 1):
        return "stale"
    if not strategy:
        return "missing"
    if link.get("verification") != "verified":
        return "unknown"
    role, applicability = link.get("role"), link.get("applicability")
    if role in {"preferred", "alternative"} and applicability == "applicable":
        return "applicable"
    if role == "rejected" and applicability in {"inapplicable", "not_applicable"}:
        return "rejected"
    return "unknown"


def classify_rows(rows, question):
    """Buckets for one question's relations, aligned with ``rows``.

    P0-03: the same strategy may be preferred for one solution and
    rejected for another, so relations are kept apart by link identity
    and solution key.  But when applicable and rejected conclusions for
    the same strategy overlap (same solution key, or either side unbound
    to a solution), the conclusions conflict: both sides degrade to
    ``unknown`` instead of any entry point picking the first row.
    """
    buckets = [classify_link(row.get("link") or {}, question, row.get("strategy"))
               for row in rows]
    original = list(buckets)
    for index, row in enumerate(rows):
        if original[index] not in {"applicable", "rejected"}:
            continue
        link = row.get("link") or {}
        for other_index, other in enumerate(rows):
            if other_index == index or original[other_index] not in {
                    "applicable", "rejected"}:
                continue
            if original[other_index] == original[index]:
                continue
            other_link = other.get("link") or {}
            if other_link.get("strategy_id") != link.get("strategy_id"):
                continue
            keys = {link.get("solution_key"), other_link.get("solution_key")}
            if len(keys) == 1 or None in keys:
                buckets[index] = "unknown"
                break
    return buckets


def _family(question, link):
    return (question.get("primary_node_id"),
            (question.get("source") or {}).get("type"),
            tuple(sorted(link.get("matched_conditions", ()))))


def _pair_score(left, right):
    """Prefer a shared strategy across visibly different question families."""
    score = 0
    if left["strategy"]["id"] == right["strategy"]["id"]:
        score += 4
    shared = set(left["link"].get("matched_conditions", ())) & \
        set(right["link"].get("matched_conditions", ()))
    score += min(len(shared), 3)
    lf, rf = _family(left["question"], left["link"]), _family(right["question"], right["link"])
    score += sum(1 for a, b in zip(lf, rf) if a != b)
    return score


def _example(entry, node_meta):
    question, link, strategy = entry["question"], entry["link"], entry["strategy"]
    roles = []
    for formula in node_meta.get("formulas", ()):
        for variable in formula.get("variables", ()):
            roles.append(f"{variable.get('symbol')}：{variable.get('meaning')}")
    for node_link in question.get("node_links") or []:
        if node_link.get("reason"):
            roles.append(f"语义角色依据：{node_link['reason']}")
    steps = _unique(strategy.get("steps", ()))
    return {
        "question_id": question["id"], "question_revision": question.get("revision", 1),
        "stem_excerpt": str(question.get("stem", ""))[:160],
        "primary_node_id": question.get("primary_node_id"),
        "source_type": (question.get("source") or {}).get("type"),
        "key_conditions": _unique(link.get("matched_conditions", ())),
        "variable_roles": _unique(roles),
        "strategy_id": strategy["id"], "strategy_title": strategy["title"],
        "first_step": steps[0] if steps else "",
    }


def structure_comparison(repo, node_meta, questions, rows_by_question, *, drafts=False, can_reveal=None):
    """Comparison dict for the model card, or a gap-only dict.

    ``rows_by_question`` maps question id -> repository rows
    ({"link": ..., "strategy": ...}) already fetched by the caller.
    """
    entries, rejected = [], []
    for question in questions:
        if can_reveal is not None and not can_reveal(question["id"]):
            continue
        rows = list(rows_by_question.get(question["id"], ()))
        for row, bucket in zip(rows, classify_rows(rows, question)):
            link, strategy = row.get("link") or {}, row.get("strategy")
            entry = {"question": question, "link": link, "strategy": strategy}
            if bucket == "applicable":
                entries.append(entry)
            elif bucket == "rejected":
                rejected.append(entry)
    # One entry per question: preferred role first, then a deterministic
    # strategy/solution/link order -- never the caller's row order.
    best = {}
    for entry in entries:
        key = entry["question"]["id"]
        rank = (0 if entry["link"].get("role") == "preferred" else 1,
                entry["strategy"]["id"], entry["link"].get("solution_key") or "",
                entry["link"].get("id") or "")
        if key not in best or rank < best[key][0]:
            best[key] = (rank, entry)
    pool = [entry for _, entry in sorted(best.values(), key=lambda item: item[1]["question"]["id"])]
    if len(pool) < 2:
        return {"examples": [], "common_conditions": [], "common_relation": "",
                "differences": [], "switch_reasons": [], "prompts": [],
                "demonstration_ids": [],
                "gaps": ["已核教学关系不足两题，不能生成两题共同结构对照（不以题面相似冒充）"]}
    pair = max(((pool[i], pool[j]) for i in range(len(pool)) for j in range(i + 1, len(pool))),
               key=lambda item: (_pair_score(*item), item[0]["question"]["id"],
                                 item[1]["question"]["id"]))
    left, right = pair
    examples = [_example(left, node_meta), _example(right, node_meta)]
    common = sorted(set(examples[0]["key_conditions"]) & set(examples[1]["key_conditions"]))
    same_strategy = left["strategy"]["id"] == right["strategy"]["id"]
    strategy_conditions = _unique(left["strategy"].get("conditions", ())) if same_strategy else []
    gaps = []
    if not common and not strategy_conditions:
        gaps.append("两题无共同已登记条件，共同关系不能自动推断")
    for example in examples:
        if not example["key_conditions"]:
            gaps.append(f"{example['question_id']} 关键条件未登记")
        if not example["variable_roles"]:
            gaps.append(f"{example['question_id']} 变量/语义角色未登记")
        if not example["first_step"]:
            gaps.append(f"{example['question_id']} 第一步未登记")
    common_parts = []
    if common:
        common_parts.append("两题均满足：" + "；".join(common))
    if same_strategy:
        common_parts.append(f"同一已核策略「{left['strategy']['title']}」"
                            + (f"，策略条件：{'；'.join(strategy_conditions)}"
                               if strategy_conditions else ""))
    differences = []
    only_left = sorted(set(examples[0]["key_conditions"]) - set(examples[1]["key_conditions"]))
    only_right = sorted(set(examples[1]["key_conditions"]) - set(examples[0]["key_conditions"]))
    if only_left:
        differences.append(f"{examples[0]['question_id']} 独有条件：" + "；".join(only_left))
    if only_right:
        differences.append(f"{examples[1]['question_id']} 独有条件：" + "；".join(only_right))
    if examples[0]["primary_node_id"] != examples[1]["primary_node_id"]:
        differences.append("主节点不同："
                           f"{examples[0]['primary_node_id']} vs {examples[1]['primary_node_id']}")
    if examples[0]["source_type"] != examples[1]["source_type"]:
        differences.append(f"来源类型不同：{examples[0]['source_type']} vs {examples[1]['source_type']}")
    if not differences:
        differences.append("已登记条件无差异，题面差异未结构化登记")
        gaps.append("两题差异未以结构化条件登记")
    switch = []
    for entry in (left, right):
        for text in _unique(entry["strategy"].get("exclusions", ())):
            switch.append(f"「{entry['strategy']['title']}」禁用：{text}")
        for item in entry["strategy"].get("counterexamples", ()):
            if can_reveal is not None and item.get("question_id") and not can_reveal(item["question_id"]):
                continue
            if item.get("description"):
                switch.append(f"反例换法：{item['description']}")
    pair_ids = {examples[0]["question_id"], examples[1]["question_id"]}
    for entry in rejected:
        if entry["question"]["id"] in pair_ids:
            switch.append(f"{entry['question']['id']} 已核不适用「{entry['strategy']['title']}」，"
                          "条件变化时不要套用")
    variations = getattr(repo, "variations", None)
    if variations:
        seen_groups = set()
        for qid in pair_ids:
            for group in variations(member_kind="question", member_id=qid, drafts=drafts):
                if group["id"] in seen_groups:
                    continue
                if can_reveal is not None and any(member.get("kind") == "question"
                        and not can_reveal(member["id"]) for member in group.get("members", ())):
                    continue
                seen_groups.add(group["id"])
                for text in _unique(group.get("changed_conditions", ())):
                    switch.append(f"变式「{group.get('title')}」改变条件：{text}，须重新核条件再选法")
    if not switch:
        gaps.append("换法原因（禁用条件/反例/变式改变条件）未登记")
    prompts = []
    if common:
        prompts.append("先指出两题共同满足的条件：" + "；".join(common)
                       + "，再说明为什么可用同一第一步。")
    prompts.append("若关键条件改变（方向、符号、同时/分段等以已登记换法原因为准），"
                   "先指出哪条条件失效，再决定是否换法。")
    return {"examples": examples, "common_conditions": common,
            "common_relation": "。".join(common_parts),
            "differences": differences, "switch_reasons": _unique(switch),
            "prompts": prompts,
            "demonstration_ids": [example["question_id"] for example in examples],
            "excluded_from_unseen": [example["question_id"] for example in examples],
            "gaps": _unique(gaps)}


def comparison_markdown(comparison):
    """Render the two-question structure comparison for the model card."""
    if not comparison or not comparison["examples"]:
        gaps = (comparison or {}).get("gaps") or ["暂无两题对照"]
        return "\n".join(f"- （缺口：{gap}）" for gap in gaps)
    lines = []
    for index, example in enumerate(comparison["examples"], 1):
        lines.append(f"**例{index} {example['question_id']}（修订 {example['question_revision']}）**"
                     + (f"：{example['stem_excerpt']}" if example["stem_excerpt"] else ""))
        lines.append("- 关键条件：" + ("；".join(example["key_conditions"]) or "（缺口：未登记）"))
        lines.append("- 变量/语义角色：" + ("；".join(example["variable_roles"]) or "（缺口：未登记）"))
        lines.append(f"- 已核策略：{example['strategy_title']}；第一步："
                     + (example["first_step"] or "（缺口：未登记）"))
    lines.append("- 共同结构：" + (comparison["common_relation"] or "（缺口：不能自动推断）"))
    lines.extend(f"- 差异：{item}" for item in comparison["differences"])
    lines.extend(f"- 换法原因：{item}" for item in comparison["switch_reasons"])
    lines.extend(f"- 对照提问：{item}" for item in comparison["prompts"])
    lines.extend(f"- 缺口：{item}" for item in comparison["gaps"])
    lines.append("- 示范题不进入未见集（要求；当前曝光记录待完善）：" + "、".join(comparison["excluded_from_unseen"]))
    return "\n".join(lines)
