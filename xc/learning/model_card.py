"""Model-card aggregation for v5.1 A5-02 (read-only, no fabricated fields)."""
PILOT_NODES = ("QR-RAT-01-007", "VR-SEN-02-002", "VR-LEX-01-001", "DA-RATE-01-001")


def model_card(repo, node_id, *, drafts=False):
    node = repo.get("node", node_id, drafts=drafts)
    if not node:
        return None
    meta, learning = node["meta"], node["meta"].get("learning", {})
    questions, seen = [], set()
    for qid in meta.get("question_ids", []):
        q = repo.get("question", qid, drafts=drafts)
        if q and (qid, q.get("revision")) not in seen:
            seen.add((qid, q.get("revision"))); questions.append(q)
    strategies, excluded = [], []
    for q in questions:
        for s in repo.question_strategies(q["id"], drafts=drafts):
            (strategies if s.get("applicability") == "applicable" else excluded).append(s)
    forward, backward = repo.links(node_id, drafts=drafts)
    gaps = [name for name, ok in (("识别信号", learning.get("signals")),
            ("必要条件", learning.get("conditions")), ("第一步", learning.get("first_step")),
            ("换法信号", learning.get("switch_signals")), ("关联真题", questions),
            ("已核适用策略", strategies)) if not ok]
    return {"node_id": node_id, "title": meta["title"], "module": meta["module"],
            "signals": learning.get("signals", []), "conditions": learning.get("conditions", []),
            "first_step": learning.get("first_step", ""), "switch_signals": learning.get("switch_signals", []),
            "questions": questions, "examples": questions[:2], "strategies": strategies,
            "excluded": excluded, "related": list(dict.fromkeys(forward + backward)),
            "practice_count": len(questions), "gaps": gaps}


def card_markdown(card):
    def lines(title, items):
        body = "\n".join("- " + str(i) for i in items) if items else "- （缺口：暂无，待内容侧补充）"
        return f"## {title}\n\n{body}"
    examples = [f"{q['id']}（修订 {q.get('revision')}）" for q in card["examples"]]
    common = "共同结构：见上方识别信号与必要条件，两例对照核对。" if len(examples) == 2 else "（缺口：不足两例，暂无独立迁移题）"
    return "\n\n".join([lines("怎么认", card["signals"]), lines("先查什么", card["conditions"]),
        lines("第一步", [card["first_step"]] if card["first_step"] else []),
        lines("何时换法", card["switch_signals"]), lines("对照两例", examples + [common]),
        f"可练题 {card['practice_count']} · 已核适用策略 {len(card['strategies'])} · 排除证据 {len(card['excluded'])}"])
