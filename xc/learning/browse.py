"""Browse scopes for the paper, module, knowledge, method and variation axes.

`LearningScope` stays the reading scope for the handbook. A `BrowseScope` wraps
it and adds the paper axis, so the same query, filter and paging code can serve
every entry point without forcing a paper into one module.
"""
from dataclasses import dataclass, replace
from typing import Optional

from .scope import LearningScope
from .structure_comparison import classify_rows

AXES = ("paper", "module", "knowledge", "method", "variation")
AXIS_LABELS = {"paper": "原卷", "module": "模块", "knowledge": "知识点",
               "method": "方法", "variation": "变式"}

COMPLETENESS_LABELS = {"present": "完整", "incomplete": "不完整",
                       "missing": "缺题", "disputed": "有争议"}
PAPER_COMPLETENESS_LABELS = {"complete": "完整卷", "partial": "部分卷",
                             "placeholder_only": "仅题位"}
UNLABELLED = "未标注"

# The nine depth layers, kept in reading order so a reader can open one at a time.
LAYER_ORDER = ("l0_source", "l1_focus", "l2_pattern", "l3_standard", "l4_shortcut",
               "l5_compare", "l6_options", "l7_variants", "l8_feedback")
LAYER_LABELS = {"l0_source": "L0 来源", "l1_focus": "L1 考点", "l2_pattern": "L2 辨型",
                "l3_standard": "L3 常规解", "l4_shortcut": "L4 速解", "l5_compare": "L5 对比",
                "l6_options": "L6 选项", "l7_variants": "L7 变式", "l8_feedback": "L8 复盘"}


@dataclass(frozen=True)
class BrowseScope:
    """One browsable slice. `axis` decides which fields carry meaning."""

    axis: str = "knowledge"
    module: Optional[str] = None
    category_id: Optional[str] = None
    model_id: Optional[str] = None
    node_id: Optional[str] = None
    chapter_id: Optional[str] = None
    curriculum_id: Optional[str] = None
    paper_id: Optional[str] = None
    occurrence_id: Optional[str] = None
    method_id: Optional[str] = None
    strategy_id: Optional[str] = None
    variation_id: Optional[str] = None
    drafts: bool = False

    def __post_init__(self):
        if self.axis not in AXES:
            raise ValueError(f"未知浏览轴 {self.axis}")
        if self.axis == "paper" and not self.paper_id:
            raise ValueError("原卷轴必须指定 paper_id")

    @property
    def key(self):
        """Stable identity used for anchors and history, never for scoring."""
        fields = {
            "paper": ("paper_id", "occurrence_id", "module"),
            "module": ("module",),
            "knowledge": ("module", "category_id", "model_id", "node_id", "chapter_id"),
            "method": ("method_id", "strategy_id", "module"),
            "variation": ("variation_id", "module"),
        }[self.axis]
        return (self.axis, self.drafts) + tuple(getattr(self, field) for field in fields)

    def learning(self):
        """The handbook scope this browse axis delegates to."""
        return LearningScope(module=self.module, category_id=self.category_id,
                             model_id=self.model_id, node_id=self.node_id,
                             chapter_id=self.chapter_id, drafts=self.drafts,
                             curriculum_id=self.curriculum_id)

    def with_module(self, module):
        return replace(self, module=module)

    def label(self):
        parts = [AXIS_LABELS[self.axis]]
        if self.axis == "paper":
            parts.append(self.paper_id)
            if self.occurrence_id:
                parts.append(self.occurrence_id)
        elif self.axis == "method":
            parts.append(self.strategy_id or self.method_id or UNLABELLED)
        elif self.axis == "variation":
            parts.append(self.variation_id or UNLABELLED)
        else:
            parts.extend(value for value in (self.module, self.node_id) if value)
        if self.drafts:
            parts.append("含待审核")
        return " · ".join(parts)


def scope_question_ids(repository, scope):
    """Questions reachable from one scope, in the axis' own reading order.

    A paper keeps first-appearance order and never dedupes by canonical content,
    so two slots of one logical question stay two positions.
    """
    drafts = scope.drafts
    if scope.axis == "paper":
        if scope.occurrence_id:
            slot = repository.get("occurrence", scope.occurrence_id, drafts=drafts)
            return (slot["question_id"],) if slot and slot.get("question_id") else ()
        return tuple(item["slot"]["question_id"] for item in
                     repository.paper_slots(scope.paper_id, drafts=drafts, limit=None)["slots"]
                     if item["slot"].get("question_id"))
    if scope.axis == "module":
        return tuple(item["id"] for item in repository.search(
            "question", module=scope.module, drafts=drafts, limit=-1))
    if scope.axis == "method":
        if scope.strategy_id:
            # P0-04: the method axis follows the shared verdict, not the
            # role alone -- only a verified, consistent, current-revision
            # applicable relation (and no conflicting rejection of the
            # same strategy/solution) puts a question on this axis.
            by_question = {}
            for item in repository.strategy_questions(scope.strategy_id, drafts=drafts):
                if item["question"]:
                    by_question.setdefault(item["question"]["id"], []).append(item)
            return tuple(qid for qid, rows in by_question.items()
                         if "applicable" in classify_rows(rows, rows[0]["question"]))
        return tuple(item["id"] for item in repository.search(
            "question", module=scope.module, drafts=drafts, limit=-1,
            matches=lambda item: scope.method_id in item.get("method_ids", [])))
    if scope.axis == "variation":
        for group in repository.variations(member_kind=None, member_id=None,
                                           module=scope.module, drafts=drafts):
            if group["id"] == scope.variation_id:
                return tuple(member["id"] for member in group["members"]
                             if member["kind"] == "question")
        return ()
    return tuple(item["id"] for item in repository.search(
        "question", module=scope.module, drafts=drafts, limit=-1,
        matches=lambda item: _in_knowledge_scope(item, scope)))


def _in_knowledge_scope(question, scope):
    nodes = [question.get("primary_node_id"), *question.get("related_node_ids", [])]
    return scope.node_id is None or scope.node_id in nodes


def paper_tree(papers):
    """Group papers for the tree: exam series → region → year → session/variant.

    Papers without a field land under 未标注 instead of being dropped, because a
    real import often knows the year before it knows the region.
    """
    tree = {}
    for paper in papers:
        series = paper.get("exam_series") or UNLABELLED
        region = paper.get("region_code") or UNLABELLED
        year = paper.get("exam_year")
        year_label = f"{year} 年" if year else UNLABELLED
        session = paper.get("session_label") or paper.get("variant_normalized") or UNLABELLED
        tree.setdefault(series, {}).setdefault(region, {}).setdefault(
            year_label, {}).setdefault(session, []).append(paper)
    return _ordered_tree(tree)


def _sort_key(label):
    """Known labels first, 未标注 last, then a readable natural order."""
    return (label == UNLABELLED, label)


def _ordered_tree(tree):
    nodes = []
    for series in sorted(tree, key=_sort_key):
        regions = []
        for region in sorted(tree[series], key=_sort_key):
            years = []
            for year in sorted(tree[series][region], key=_year_key):
                sessions = []
                for session in sorted(tree[series][region][year], key=_sort_key):
                    papers = sorted(tree[series][region][year][session],
                                    key=lambda item: item.get("id", ""))
                    sessions.append({"label": session, "papers": papers,
                                     "count": len(papers)})
                years.append({"label": year, "sessions": sessions,
                              "count": sum(item["count"] for item in sessions)})
            regions.append({"label": region, "years": years,
                            "count": sum(item["count"] for item in years)})
        nodes.append({"label": series, "regions": regions,
                      "count": sum(item["count"] for item in regions)})
    return nodes


def _year_key(label):
    digits = label.replace(" 年", "")
    return (label == UNLABELLED, -int(digits) if digits.isdigit() else 0, label)


def paper_label(paper):
    """Tree label for one paper: 卷型 · 批次 · 状态 · 题位数量."""
    parts = [paper.get("variant_normalized") or paper.get("variant_raw") or paper.get("id")]
    if paper.get("session_label") and paper.get("session_label") != parts[0]:
        parts.append(paper["session_label"])
    completeness = PAPER_COMPLETENESS_LABELS.get(paper.get("completeness"), "")
    if completeness:
        parts.append(completeness)
    expected, observed = paper.get("expected_slots"), paper.get("observed_slots")
    if expected is not None or observed is not None:
        parts.append(f"{observed if observed is not None else '?'}/{expected if expected is not None else '?'} 题位")
    if paper.get("status") and paper["status"] != "published":
        parts.insert(0, "待审核")
    return " · ".join(parts)


def slot_number_label(slot):
    number = slot.get("source_number")
    basis = slot.get("number_basis")
    original = slot.get("original_number")
    if number and basis == "original_number":
        return f"原卷第 {number} 题"
    if original:
        if number and basis == "source_order":
            return f"来源序号 {number} · 原卷第 {original} 题"
        return f"原卷第 {original} 题"
    if number and basis == "source_order":
        return f"来源序号 {number}（原卷题号未知）"
    if number:
        return f"来源编号 {number}（编号口径待核）"
    return f"题位 {slot.get('slot_key') or slot.get('ordinal', '?')}（原卷题号未知）"


def slot_label(slot, question=None):
    """Tree label for one slot: 题号 or 缺题原因. No stem summary --
    expanding a paper must not expose every slot (step 4)."""
    parts = [slot_number_label(slot)]
    if question:
        pass
    elif slot.get("completeness") == "present":
        parts.append("题目未公开")
    else:
        parts.append(COMPLETENESS_LABELS.get(slot.get("completeness"), "缺题"))
    if slot.get("completeness") == "disputed":
        parts.append("有争议")
    return " · ".join(item for item in parts if item)


def _summary(text, limit=40):
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else flat[:limit] + "…"


def slot_markdown(slot, paper=None, question=None, materials=(), analyses=(), *, revealed=False,
                  strategies=(), layers=None, missing_images=()):
    """Reading pane for one slot. Answer fields are never part of the output."""
    lines = []
    paper = paper or {}
    heading = [f"题位 {slot.get('ordinal', '?')}"]
    heading.append(slot_number_label(slot))
    lines.append("## " + " · ".join(heading))

    meta = [f"卷：{paper_label(paper) if paper else slot.get('paper_id', UNLABELLED)}"]
    meta.append(f"题位状态：{COMPLETENESS_LABELS.get(slot.get('completeness'), slot.get('completeness', UNLABELLED))}")
    if slot.get("status") and slot["status"] != "published":
        meta.append("待审核")
    lines.append("、".join(meta))

    source = paper_source_line(paper)
    if source:
        lines.append(source)

    if slot.get("completeness") in {"missing", "incomplete", "disputed"}:
        reason = slot.get("reason") or "来源未说明原因"
        label = COMPLETENESS_LABELS.get(slot["completeness"], "异常")
        lines.append(f"> **{label}**：{reason}")

    if not question:
        if slot.get("completeness") == "present":
            lines.append("本题题目记录尚未公开或已下架，题位与卷面顺序照常保留。")
        else:
            lines.append("本题暂无可阅读的题目记录。本卷题序与题位仍然保留。")
        return "\n\n".join(lines)

    lines.append(f"模块：{question.get('module', UNLABELLED)} · "
                 f"难度 {question.get('difficulty', '未标注')}")
    for material in materials:
        if material:
            lines.append(f"### 材料 · {material.get('title', material.get('id'))}\n\n"
                         f"{material.get('body_markdown', '')}")
        else:
            lines.append("### 材料\n\n材料不可用或尚未导入。")
    lines.append(f"### 题干\n\n{question.get('stem', '')}")
    options = []
    for option in question.get("options", []):
        content = option.get("text")
        if not content and option.get("latex"):
            content = "$" + option["latex"] + "$"
        if not content:
            content = option.get("alt") or "（含受控附件）"
        options.append(f"- **{option['key']}**. {content}")
        for aid in option.get("asset_ids", []):
            options.append(f"\n  ![选项 {option['key']} 附图](xc-asset:{aid})")
    if options:
        lines.append("### 选项\n\n" + "\n".join(options))
    if question.get("paper_options_incomplete"):
        lines.append("> 原卷选项映射不完整，仅显示已知选项。")
    if missing_images:
        lines.append("> **缺图**：" + "、".join(missing_images)
                     + " 无法读取。题干与选项文字照常显示，缺图不代表题目缺失。")

    lines.append(_analysis_block(analyses, revealed, layers))
    lines.append(_strategy_block(strategies, question))
    return "\n\n".join(lines)


def _unknown_reason(link, rows, question):
    """Why a relation is neither usable nor a counterexample (P0-04)."""
    verification = link.get("verification")
    if verification == "disputed":
        return "关系有争议，待核，不作可用或反例结论"
    if verification != "verified":
        return "关系未核，不作可用或反例结论"
    peers = [item["link"] for item in rows
             if item["link"].get("strategy_id") == link.get("strategy_id")]
    conclusions = {(peer.get("role"), peer.get("applicability")) for peer in peers}
    if len(peers) > 1 and len(conclusions) > 1:
        return "同策略结论冲突，待核，不自动取第一条"
    return "角色与适用性不一致，待核，不作可用或反例结论"


def _strategy_block(links, question=None):
    """Applied, rejected and unknown relations stay in separate sections.

    P0-04: the original paper uses the shared ``classify_rows`` verdict.
    Only verified applicable relations are shown as usable and only
    verified rejections as counterexamples; disputed, unverified,
    contradictory or conflicting relations are named as pending, never
    as usable.  Rows carrying none of the contract's verdict fields are
    pre-contract minimal rows and keep their role-only reading;
    repository rows always carry those fields.
    """
    if not links:
        return "### 方法与套路\n\n本题尚未登记具体套路。通用方法见主知识点。"
    question = question or {}
    buckets = classify_rows(links, question)
    applied, rejected, unknown, unlinked = [], [], [], []
    for item, bucket in zip(links, buckets):
        link = item["link"]
        strategy = item.get("strategy") or {}
        title = strategy.get("title") or link.get("strategy_id")
        legacy = not {"verification", "applicability", "question_revision"} & set(link)
        if legacy:
            bucket = ("rejected" if link.get("role") == "rejected"
                      else "missing" if not strategy else "applicable")
        if bucket == "rejected":
            rejected.append(f"- {title}：本例不适用。")
        elif bucket == "missing" or not strategy:
            unlinked.append(f"- {link.get('strategy_id')}：套路记录不可用。")
        elif bucket == "applicable":
            note = "；".join(strategy.get("conditions", [])[:2])
            applied.append(f"- **{title}**" + (f"：{note}" if note else ""))
        elif bucket == "stale":
            unknown.append(f"- {title}：关系属于旧修订，待核，不作可用或反例结论。")
        else:
            unknown.append(f"- {title}：{_unknown_reason(link, links, question)}。")
    blocks = ["### 方法与套路"]
    blocks.append("\n".join(applied) if applied else "本题尚未登记可用套路。")
    if unknown:
        blocks.append("### 待核关系\n\n" + "\n".join(unknown))
    if unlinked:
        blocks.append("\n".join(unlinked))
    if rejected:
        blocks.append("### 反例\n\n" + "\n".join(rejected))
    return "\n\n".join(blocks)


def _analysis_block(analyses, revealed, layers=None):
    if not analyses:
        return "### 解析\n\n暂无解析。本卷未登记解析，题干与题序照常保留。"
    head = "### 解析"
    if not revealed:
        names = sorted({name for item in analyses for name in item.get("layers", [])})
        return (f"{head}\n\n已登记 {len(analyses)} 份解析，默认折叠。"
                f"包含层次：{'、'.join(names) if names else '尚未分层'}。"
                "点击「展开解析」后再阅读。")
    blocks = []
    for item in analyses:
        origin = "参考解析" if item.get("origin") == "source_analysis" else "自研解析"
        if item.get("evidence"):
            origin += " · 有证据"
        if item.get("status") and item["status"] != "published":
            origin += " · 待审核"
        blocks.append(f"#### {item.get('solution_key', item.get('id'))} · {origin}")
        content = item.get("layers", {})
        order = [name for name in LAYER_ORDER if name in content]
        order += [name for name in sorted(content) if name not in LAYER_ORDER]
        for name in order:
            if layers is not None and name not in layers:
                continue
            body = content[name]
            text = body.get("content") if isinstance(body, dict) else body
            blocks.append(f"**{LAYER_LABELS.get(name, name)}**：{text}")
        if item.get("source_ref"):
            blocks.append(f"来源：{item['source_ref']}")
    return head + "\n\n" + "\n\n".join(blocks)


def paper_source_line(paper):
    """Source sentence for the reading header; never invents a source."""
    if paper is None:
        return ""
    parts = []
    if paper.get("exam_series"):
        parts.append(paper["exam_series"])
    if paper.get("region_code"):
        parts.append(paper["region_code"])
    if paper.get("exam_year"):
        parts.append(f"{paper['exam_year']} 年")
    if paper.get("session_label"):
        parts.append(paper["session_label"])
    if paper.get("variant_raw") and paper.get("variant_raw") != paper.get("variant_normalized"):
        parts.append(f"原始卷名 {paper['variant_raw']}")
    if not parts:
        return "来源：尚未登记考试、地区与年度。"
    line = "来源：" + " · ".join(parts)
    if paper.get("source_nature"):
        line += f"（{paper['source_nature']}）"
    return line
