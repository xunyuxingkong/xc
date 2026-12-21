"""A5-04/05 single-card comparison of methods for one question revision.

Only verified-applicable strategy relations count as comparable methods.
Rejected relations are switch-away evidence, unverified relations stay
unknown, and a lone method is reported as a gap instead of inventing a
second one.  An analysis segment is attached only through an exact
``solution_key`` match; without one it is never guessed onto a method.
Timing is shown only with its source, and a single sample never ranks
methods or claims one is fastest.
"""

from .structure_comparison import classify_rows

ROLE_ORDER = {"preferred": 0, "alternative": 1, "rejected": 2}


def _unique(items):
    return list(dict.fromkeys(str(item) for item in items if str(item).strip()))


def _rank(link):
    """Deterministic relation order; never the caller's row order."""
    return (ROLE_ORDER.get(link.get("role"), 3), link.get("strategy_id") or "",
            link.get("solution_key") or "", link.get("id") or "")


def method_comparison(repo, question_id, *, drafts=False, selected_strategy_id=None,
                      elapsed_ms=None):
    """Comparison card data for the question's current revision, or None."""
    question = repo.get("question", question_id, drafts=drafts)
    if not question:
        return None
    revision = question.get("revision", 1)
    analyses = {}
    for item in repo.analyses(question_id, drafts=drafts, revealed=True):
        if item.get("question_revision") == revision:
            analyses[item["solution_key"]] = item

    # P0-03/P0-04: one shared verdict for the question's relations, and
    # every relation kept under its own link id / solution key -- a
    # conflicting pair degrades to unknown on both sides and same-strategy
    # relations are never collapsed to the first row.
    rows = list(repo.question_strategies(question_id, drafts=drafts))
    accepted, rejected, unknown = [], [], []
    for row, status in zip(rows, classify_rows(rows, question)):
        link, strategy = row["link"], row["strategy"]
        if status in {"stale", "missing"}:
            continue
        if status == "unknown":
            unknown.append({"link_id": link.get("id"),
                            "strategy_id": strategy["id"], "title": strategy["title"],
                            "role": link.get("role"),
                            "solution_key": link.get("solution_key"),
                            "verification": link.get("verification"),
                            "applicability": link.get("applicability"),
                            "_rank": _rank(link)})
            continue
        if status == "rejected":
            rejected.append({
                "link_id": link.get("id"),
                "strategy_id": strategy["id"], "title": strategy["title"],
                "solution_key": link.get("solution_key"),
                "boundaries": _unique(strategy.get("exclusions", ())),
                "counterexamples": _unique(
                    item.get("description", "") for item in strategy.get("counterexamples", ())),
                "evidence": link.get("evidence"),
                "_rank": _rank(link),
            })
            continue
        solution_key = link.get("solution_key")
        analysis = analyses.get(solution_key) if solution_key else None
        steps = _unique(strategy.get("steps", ()))
        key_calculation = list(steps[1:])
        if analysis:
            key_calculation.extend(
                f"{name}：{layer['content']}"
                for name, layer in sorted(analysis.get("layers", {}).items())
                if layer.get("content"))
        gaps = []
        if not steps:
            gaps.append("第一步未登记")
        if not key_calculation:
            gaps.append("关键计算未登记")
        if not solution_key:
            gaps.append("关系未绑定 solution_key，解析段不挂载到本方法")
        elif analysis is None:
            gaps.append("solution_key 对应的当前修订解析缺失")
        if not strategy.get("exclusions"):
            gaps.append("适用边界未登记")
        if selected_strategy_id == strategy["id"] and elapsed_ms:
            timing = (f"本次作答实测 {elapsed_ms / 1000:.1f} 秒"
                      "（来源：本次 attempt；单次样本，不作方法排名）")
        else:
            timing = "无同题真实计时来源；不宣称最快"
        accepted.append({
            "_rank": _rank(link),
            "link_id": link.get("id"),
            "strategy_id": strategy["id"], "title": strategy["title"],
            "role": link.get("role"), "status": strategy.get("status"),
            "selected": selected_strategy_id == strategy["id"],
            "conditions": _unique([*link.get("matched_conditions", ()),
                                   *strategy.get("conditions", ())]),
            "first_step": steps[0] if steps else "",
            "key_calculation": _unique(key_calculation),
            "boundaries": _unique(strategy.get("exclusions", ())),
            "counterexamples": _unique(
                item.get("description", "") for item in strategy.get("counterexamples", ())),
            "solution_key": solution_key,
            "analysis_id": analysis["id"] if analysis else None,
            "timing_source": timing,
            "gaps": gaps,
            "_node_ids": set(strategy.get("node_ids", ())),
            "_conditions": set(_unique([*link.get("matched_conditions", ()),
                                        *strategy.get("conditions", ())])),
        })

    methods = sorted(accepted, key=lambda item: item["_rank"])
    rejected.sort(key=lambda item: item["_rank"])
    unknown.sort(key=lambda item: item["_rank"])
    # Two relations of one strategy are kept, but they are one method:
    # comparability counts distinct strategies, not relations.
    distinct_methods = {item["strategy_id"] for item in methods}
    comparable = len(distinct_methods) >= 2
    common_conditions = []
    common_nodes = []
    if comparable:
        common_conditions = sorted(set.intersection(
            *(item["_conditions"] for item in methods)))
        common_nodes = sorted(set.intersection(*(item["_node_ids"] for item in methods)))
    for item in methods:
        item.pop("_rank"); item.pop("_node_ids"); item.pop("_conditions")
    for item in (*rejected, *unknown):
        item.pop("_rank")

    gaps = []
    if not methods:
        gaps.append("本题当前修订没有已核适用方法，不能生成方法比较")
    elif not comparable:
        gaps.append("只有一种已核适用方法；第二方法缺口明确，不伪造")
    if comparable and not common_conditions and not common_nodes:
        gaps.append("共同结构未以相同条件或节点登记，不能自动推断")
    if unknown:
        gaps.append(f"{len(unknown)} 条关系未核实/有争议/结论冲突，不计入可比方法，也不判错")

    switch_prompts = []
    if comparable:
        titles = "、".join(dict.fromkeys(item["title"] for item in methods))
        switch_prompts.append(
            f"可在已核适用方法间切换（{titles}）；切换前逐项复核目标方法的条件与边界。")
    elif methods:
        switch_prompts.append(
            "当前方法条件失效时先停用它，回到常规保底解法；不要把未核关系当替代方法。")
    for item in rejected:
        reasons = item["boundaries"] or item["counterexamples"]
        detail = "；".join(reasons) if reasons else "失效条件未登记，待内容侧补充"
        switch_prompts.append(
            f"反例换法：不要套用「{item['title']}」——{detail}。改选已核适用方法或常规保底。")
    for item in methods:
        for text in item["counterexamples"]:
            switch_prompts.append(f"「{item['title']}」失效信号：{text}。出现时重新核条件并换法。")

    return {
        "question_id": question_id, "question_revision": revision,
        "methods": methods, "rejected": rejected, "unknown": unknown,
        "common_conditions": common_conditions, "common_node_ids": common_nodes,
        "switch_prompts": _unique(switch_prompts), "gaps": gaps,
        "comparable": comparable,
    }


def comparison_markdown(card):
    """Render the comparison as one card; missing fields stay explicit gaps."""
    if not card:
        return ""
    lines = ["### 单卡方法比较（同题 · 当前修订）", ""]
    if card["common_conditions"] or card["common_node_ids"]:
        common = [*card["common_conditions"],
                  *(f"共同节点 {item}" for item in card["common_node_ids"])]
        lines.append("**共同结构**：" + "；".join(common))
        lines.append("")
    if not card["methods"]:
        lines.append("- （缺口：没有已核适用方法）")
    for item in card["methods"]:
        marker = "（本次所选）" if item["selected"] else ""
        lines.append(f"#### {item['title']}{marker}")
        lines.append("- 条件：" + ("；".join(item["conditions"]) or "（缺口：未登记）"))
        lines.append("- 第一步：" + (item["first_step"] or "（缺口：未登记）"))
        lines.append("- 关键计算：" + ("；".join(item["key_calculation"]) or "（缺口：未登记）"))
        lines.append("- 适用边界：" + ("；".join(item["boundaries"]) or "（缺口：未登记）"))
        lines.append(f"- 耗时来源：{item['timing_source']}")
        for gap in item["gaps"]:
            lines.append(f"- 缺口：{gap}")
        lines.append("")
    for prompt in card["switch_prompts"]:
        lines.append(f"- 换法提示：{prompt}")
    for gap in card["gaps"]:
        lines.append(f"- 缺口：{gap}")
    return "\n".join(lines).strip()
