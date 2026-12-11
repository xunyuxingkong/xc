"""Same-method practice over verified strategy applications.

Only relations that were verified as applicable enter a practice session. The
method a learner actually used is recorded only when the learner picks it:
linking a question to a strategy never counts as evidence of use.

Hints come from the strategy record itself (conditions, exclusions, steps).
They never quote an analysis layer, because a layer may already contain the
answer. Analyses, counterexamples and variations are revealed after submission.
"""
from random import Random

from ..projections import is_gradable, public_question
from .exercises import question_materials

HINT_SOURCES = (("conditions", "strategy_condition"), ("exclusions", "strategy_exclusion"),
                ("steps", "strategy_step"))
ROLE_ORDER = {"standard": 0, "shortcut": 1, "alternative": 2}
LINK_ORDER = {"preferred": 0, "alternative": 1}


def hint_levels(strategy):
    """Every hint this strategy can give, in reveal order."""
    hints = []
    for field, source_kind in HINT_SOURCES:
        for index, text in enumerate(strategy.get(field, ())):
            hints.append({"level": len(hints) + 1, "source_kind": source_kind,
                          "source_ref": f"{field}[{index}]", "text": text})
    return hints


def face(question, materials):
    """Question face with its materials and assets, never the answer."""
    assets = set(question.get("assets", []))
    lines = []
    for index, material in enumerate(materials, 1):
        lines.append(f"### 材料 {index}\n\n{material['body_markdown']}")
        assets.update(material.get("assets", ()))
    lines.append(question["stem"])
    if question["question_type"] != "calculation":
        for option in question["options"]:
            text = option.get("text") or ("$" + option["latex"] + "$" if option.get("latex") else "")
            lines.append(f"**{option['key']}**. {text}")
            for identifier in option.get("asset_ids", ()):
                assets.add(identifier)
                lines.append(f"![选项附图](xc-asset:{identifier})")
    return "\n\n".join(lines), tuple(sorted(assets))


class MethodPracticeService:
    def __init__(self, repository, training, can_practice, *, rng=None):
        self.repo = repository
        self.training = training
        self.can_practice = can_practice
        self.rng = rng if rng is not None else Random()
        self.pending = None
        self.seen = {}

    def discard(self):
        self.pending = None

    def pending_is_locked(self):
        return self.pending is not None and not self.can_practice(self.pending["question"]["id"])

    # ---------- verified relations ----------

    def _usable(self, link, question, *, drafts):
        """One relation, or None when it may not enter a practice session."""
        if not question or link.get("role") == "rejected":
            return None
        if link.get("verification") != "verified" or link.get("applicability") != "applicable":
            return None
        if link.get("question_revision") != question.get("revision", 1):
            return None
        strategy = self.repo.get("strategy", link["strategy_id"], drafts=drafts)
        if not strategy:
            return None
        return {"link": link, "question": question, "strategy": strategy}

    def _by_strategy(self, strategy_id, *, drafts):
        rows = (self._usable(row["link"], row["question"], drafts=drafts)
                for row in self.repo.strategy_questions(strategy_id, drafts=drafts))
        return [row for row in rows if row]

    def _by_question(self, question_id, *, drafts):
        question = self.repo.get("question", question_id, drafts=drafts)
        if not question:
            return []
        rows = (self._usable(row["link"], question, drafts=drafts)
                for row in self.repo.question_strategies(question_id, drafts=drafts))
        return [row for row in rows if row]

    def strategies(self, module, *, drafts):
        """Strategies of one module that have at least one usable question."""
        result = []
        for strategy in self.repo.search("strategy", module=module, drafts=drafts, limit=-1):
            rows = self._by_strategy(strategy["id"], drafts=drafts)
            questions = {row["question"]["id"] for row in rows if is_gradable(row["question"])}
            if not questions:
                continue
            result.append({"id": strategy["id"], "title": strategy["title"],
                           "module": strategy.get("module"), "status": strategy.get("status"),
                           "method_ids": list(strategy.get("method_ids", ())),
                           "node_ids": list(strategy.get("node_ids", ())),
                           "question_count": len(questions)})
        return result

    def solutions(self, question_id, *, drafts):
        """Verified strategies applicable to one question, preferred first."""
        rows = self._by_question(question_id, drafts=drafts)
        rows.sort(key=lambda row: (LINK_ORDER.get(row["link"]["role"], 2), row["strategy"]["id"]))
        return [{"strategy_id": row["strategy"]["id"], "title": row["strategy"]["title"],
                 "role": row["link"]["role"], "link_id": row["link"]["id"],
                 "hint_count": len(hint_levels(row["strategy"]))} for row in rows]

    # ---------- one practice question ----------

    def _prepare(self, question, strategy, link, *, drafts):
        group, materials = question_materials(self.repo, question, drafts=drafts)
        if (question.get("group_id") and not group) or any(item is None for item in materials.values()):
            return False
        self.pending = {"question": question, "strategy": strategy or {}, "link": link,
                        "materials": list(materials.values())}
        return True

    def next_question(self, strategy_id, *, drafts):
        """Draw one question whose verified relation to this strategy still holds."""
        self.discard()
        strategy = self.repo.get("strategy", strategy_id, drafts=drafts)
        if not strategy:
            raise KeyError(strategy_id)
        rows = self._by_strategy(strategy_id, drafts=drafts)
        candidates = [row for row in rows if is_gradable(row["question"])
                      and self.can_practice(row["question"]["id"])]
        seen = self.seen.setdefault(strategy_id, set())
        self.rng.shuffle(candidates)
        for row in sorted(candidates, key=lambda item: item["question"]["id"] in seen):
            question = self.repo.get("question", row["question"]["id"], drafts=drafts)
            if not question or not self._prepare(question, strategy, row["link"], drafts=drafts):
                continue
            if question["id"] in seen:
                seen.clear()
            seen.add(question["id"])
            return self.prompt(drafts=drafts)
        return None

    def prompt(self, *, drafts):
        if self.pending is None:
            raise ValueError("请先选择一条套路并开始练习。")
        question = self.pending["question"]
        strategy = self.pending["strategy"]
        body, assets = face(question, self.pending["materials"])
        return {"strategy": {"id": strategy.get("id"), "title": strategy.get("title"),
                             "status": strategy.get("status")} if strategy else None,
                "question": public_question(question),
                "body": body, "assets": assets,
                "solutions": self.solutions(question["id"], drafts=drafts),
                "draft": question["status"] != "published"}

    # ---------- attempt, hints, result ----------

    def begin(self, selection, *, drafts):
        """Open the attempt once the learner states which solution they use."""
        if self.pending is None:
            raise ValueError("请先开始一道同法练习题。")
        question = self.pending["question"]
        if self.pending_is_locked():
            self.discard()
            raise ValueError("本题属于尚未交卷的模考。")
        if selection is None:
            context = {"strategy_id": None, "link_id": None}
        else:
            chosen = next((item for item in self.solutions(question["id"], drafts=drafts)
                           if item["strategy_id"] == selection), None)
            if chosen is None:
                raise ValueError("这个解法没有经过验证适用于本题。")
            context = {"strategy_id": chosen["strategy_id"], "link_id": chosen["link_id"]}
        return self.training.start(question, materials=self.pending["materials"], strategy=context)

    def reveal_hint(self, attempt_id, level, *, drafts):
        if self.pending is None:
            raise ValueError("请先开始一道同法练习题。")
        question = self.pending["question"]
        context = self.training.attempt_context(attempt_id)
        if not context or context["strategy_id"] is None:
            raise ValueError("未选定解法，没有可给的套路提示。")
        strategy = self.repo.get("strategy", context["strategy_id"], drafts=drafts)
        if not strategy:
            raise ValueError("所选解法已不可用。")
        hint = next((item for item in hint_levels(strategy) if item["level"] == level), None)
        if hint is None:
            raise ValueError("这一级提示不存在。")
        self.training.record_hint(attempt_id, question_id=question["id"],
                                  question_revision=question.get("revision", 1),
                                  strategy_id=strategy["id"], level=level,
                                  source_kind=hint["source_kind"], source_ref=hint["source_ref"])
        return hint

    def revealed_hints(self, attempt_id, *, drafts):
        context = self.training.attempt_context(attempt_id)
        events = self.training.hint_events(attempt_id)
        if not context or not context["strategy_id"] or not events:
            return []
        strategy = self.repo.get("strategy", context["strategy_id"], drafts=drafts)
        if not strategy:
            return []
        lookup = {item["level"]: item for item in hint_levels(strategy)}
        return [dict(lookup[event["level"]], recorded_at=event["created_at"])
                for event in events if event["level"] in lookup]

    def result(self, attempt_id, *, drafts):
        """What the learner may see after submitting: solutions, counterexamples, variations."""
        with self.training._connection() as conn:
            attempt = conn.execute("SELECT question_id, revision, correct, submitted_at FROM attempts "
                                   "WHERE id=?", (attempt_id,)).fetchone()
        context = self.training.attempt_context(attempt_id)
        if not attempt or not context or not attempt["submitted_at"]:
            return None
        current = self.repo.get("question", attempt["question_id"], drafts=drafts)
        if not current:
            return None
        analyses = [item for item in self.repo.analyses(attempt["question_id"], drafts=drafts, revealed=True)
                    if item["question_revision"] == attempt["revision"]]
        analyses.sort(key=lambda item: (ROLE_ORDER.get(item["role"], 3), item["solution_key"]))
        strategy = (self.repo.get("strategy", context["strategy_id"], drafts=drafts)
                    if context["strategy_id"] else None)
        return {
            "attempt_id": attempt_id, "question_id": attempt["question_id"],
            "revision": attempt["revision"], "correct": bool(attempt["correct"]),
            "hint_count": context["hint_count"],
            "independent_answer": bool(context["independent_answer"]),
            "selected_strategy_id": context["strategy_id"],
            "strategy": strategy,
            "solutions": [{"analysis_id": item["id"], "solution_key": item["solution_key"],
                           "role": item["role"], "origin": item["origin"], "status": item["status"],
                           "layers": [{"name": name, "content": layer["content"],
                                       "reference_ids": list(layer.get("reference_ids", ()))}
                                      for name, layer in sorted(item["layers"].items())]}
                          for item in analyses],
            "counterexamples": list((strategy or {}).get("counterexamples", ())),
            "variations": self._variations(attempt["question_id"], drafts=drafts),
            "back_to_study": self._back_to_study(current),
            "revision_drift": current.get("revision", 1) != attempt["revision"],
        }

    def _variations(self, question_id, *, drafts):
        groups = self.repo.variations(member_kind="question", member_id=question_id, drafts=drafts)
        items = []
        for group in groups:
            members = group["members"]
            relation = next((member["relation"] for member in members
                             if member["kind"] == "question" and member["id"] == question_id), None)
            items.append({"id": group["id"], "title": group.get("title"), "origin": group.get("origin"),
                          "status": group.get("status"), "relation": relation,
                          "changed_conditions": list(group.get("changed_conditions", ())),
                          "members": [member for member in members
                                      if not (member["kind"] == "question" and member["id"] == question_id)]})
        return items

    def _back_to_study(self, question):
        node_id = question.get("primary_node_id")
        node = self.repo.get("node", node_id or "", drafts=True)
        return {"node_id": node_id if node else None, "question_id": question["id"],
                "title": (node or {}).get("meta", {}).get("title") if node else None,
                "reason": None if node else "主知识点不可用"}

    # ---------- resume ----------

    def unfinished(self, *, drafts):
        """The most recent unsubmitted same-method attempt that is still usable."""
        self.discard()
        with self.training._connection() as conn:
            rows = conn.execute("""SELECT c.strategy_id, c.link_id, a.id, a.question_id, a.revision
                                   FROM attempt_context c JOIN attempts a ON a.id=c.attempt_id
                                   WHERE a.submitted_at IS NULL ORDER BY a.rowid DESC LIMIT 20""").fetchall()
        for row in rows:
            question = self.repo.get("question", row["question_id"], drafts=drafts)
            if (not question or question.get("revision", 1) != row["revision"]
                    or not self.can_practice(question["id"])):
                continue
            strategy = (self.repo.get("strategy", row["strategy_id"], drafts=drafts)
                        if row["strategy_id"] else None)
            if not self._prepare(question, strategy, {"id": row["link_id"]}, drafts=drafts):
                continue
            return dict(self.prompt(drafts=drafts), attempt_id=row["id"], selection=row["strategy_id"],
                        hints=self.revealed_hints(row["id"], drafts=drafts))
        return None
