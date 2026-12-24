"""Same-method practice over verified strategy applications.

Only relations that were verified as applicable enter a practice session. The
method a learner actually used is recorded only when the learner picks it:
linking a question to a strategy never counts as evidence of use.

Hints come from the strategy record itself (conditions, exclusions, steps).
They never quote an analysis layer, because a layer may already contain the
answer. Analyses, counterexamples and variations are revealed after submission.
"""
from random import Random

from ..projections import is_gradable, proven_family_key, public_question, question_family_key
from .exercises import question_materials
from .method_comparison import method_comparison
from .recognition import pool_allowed
from .structure_comparison import classify_rows
from .timing import StageTimer, row_timing, unknown_timing

HINT_SOURCES = (("conditions", "strategy_condition"), ("exclusions", "strategy_exclusion"),
                ("steps", "strategy_step"))
LOCK_MESSAGE = "本题属于尚未交卷的模考。"


def _require_unlocked(can_practice, question_id):
    """P0-02: re-ask the exam lock at use time, not only when a session opens.

    A session, pending question or preview established before the exam
    started must not grade, hint, change method, resume or release feedback
    for a locked question until the exam is submitted.
    """
    if not can_practice(question_id):
        raise ValueError(LOCK_MESSAGE)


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

    def _enriched(self, question):
        return self.repo.with_family(question) \
            if hasattr(self.repo, "with_family") else question

    def _pool_allowed(self, question, *, family=None, role=None):
        """Same fail-closed gate as recognition: reserved never enters
        teaching/same-method practice; a directed family/role pool
        (e.g. 承上启下 training) requires unambiguous membership."""
        return pool_allowed(self._enriched(question), family=family, role=role)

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

    def _applicable_ids(self, question, *, drafts):
        """Link ids the shared classify_rows verdict calls applicable.

        P0-04: a conflicting preferred+rejected pair degrades to unknown
        here exactly as in browse/model_card, so it never enters practice.
        """
        rows = self.repo.question_strategies(question["id"], drafts=drafts)
        return {row["link"]["id"] for row, bucket
                in zip(rows, classify_rows(rows, question)) if bucket == "applicable"}

    def _by_strategy(self, strategy_id, *, drafts):
        result, cache = [], {}
        for row in self.repo.strategy_questions(strategy_id, drafts=drafts):
            usable = self._usable(row["link"], row["question"], drafts=drafts)
            if not usable:
                continue
            question = usable["question"]
            if question["id"] not in cache:
                cache[question["id"]] = self._applicable_ids(question, drafts=drafts)
            if usable["link"]["id"] in cache[question["id"]]:
                result.append(usable)
        return result

    def _by_question(self, question_id, *, drafts):
        question = self.repo.get("question", question_id, drafts=drafts)
        if not question:
            return []
        applicable = self._applicable_ids(question, drafts=drafts)
        rows = (self._usable(row["link"], question, drafts=drafts)
                for row in self.repo.question_strategies(question_id, drafts=drafts))
        return [row for row in rows if row and row["link"]["id"] in applicable]

    def strategies(self, module, *, drafts, family=None, role=None):
        """Strategies of one module that have at least one usable question.

        Reserved questions are never counted; with family/role only the
        directed pool (e.g. 承上启下 training) is counted."""
        result = []
        for strategy in self.repo.search("strategy", module=module, drafts=drafts, limit=-1):
            rows = self._by_strategy(strategy["id"], drafts=drafts)
            questions = {row["question"]["id"] for row in rows if is_gradable(row["question"])
                         and self.can_practice(row["question"]["id"])
                         and self._pool_allowed(row["question"], family=family, role=role)}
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
        if not self.can_practice(question_id):
            return []  # strategy titles are target labels for a locked question
        question = self.repo.get("question", question_id, drafts=drafts)
        if question is not None and not self._pool_allowed(question):
            return []  # reserved: strategy titles stay hidden outside unseen retest
        rows = self._by_question(question_id, drafts=drafts)
        rows.sort(key=lambda row: (LINK_ORDER.get(row["link"]["role"], 2),
                                   row["strategy"]["id"],
                                   row["link"].get("solution_key") or "",
                                   row["link"]["id"]))
        return [{"strategy_id": row["strategy"]["id"], "title": row["strategy"]["title"],
                 "role": row["link"]["role"], "link_id": row["link"]["id"],
                 "solution_key": row["link"].get("solution_key"),
                 "link_revision": row["link"].get("revision"),
                 "hint_count": len(hint_levels(row["strategy"]))} for row in rows]

    # ---------- one practice question ----------

    def _prepare(self, question, strategy, link, *, drafts):
        group, materials = question_materials(self.repo, question, drafts=drafts)
        if (question.get("group_id") and not group) or any(item is None for item in materials.values()):
            return False
        self.pending = {"question": question, "strategy": strategy or {}, "link": link,
                        "materials": list(materials.values())}
        return True

    def next_question(self, strategy_id, *, drafts, family=None, role=None):
        """Draw one question whose verified relation to this strategy still holds.

        Reserved questions never enter; a directed family/role pool
        (e.g. 承上启下 training 5) draws only that pool, never repeats
        within the session, and returns None when exhausted instead of
        cycling or falling back to other questions."""
        self.discard()
        strategy = self.repo.get("strategy", strategy_id, drafts=drafts)
        if not strategy:
            raise KeyError(strategy_id)
        rows = self._by_strategy(strategy_id, drafts=drafts)
        candidates = [row for row in rows if is_gradable(row["question"])
                      and self.can_practice(row["question"]["id"])
                      and self._pool_allowed(row["question"], family=family, role=role)]
        directed = family is not None or role is not None
        seen = self.seen.setdefault((strategy_id, family, role), set())
        self.rng.shuffle(candidates)
        for row in sorted(candidates, key=lambda item: item["question"]["id"] in seen):
            if directed and row["question"]["id"] in seen:
                continue
            question = self.repo.get("question", row["question"]["id"], drafts=drafts)
            if not question or not self._pool_allowed(question, family=family, role=role) \
                    or not self._prepare(question, strategy, row["link"], drafts=drafts):
                continue
            if question["id"] in seen:
                seen.clear()
            seen.add(question["id"])
            return self.prompt(drafts=drafts)
        return None

    def prompt(self, *, drafts):
        if self.pending is None:
            raise ValueError("请先选择一条套路并开始练习。")
        _require_unlocked(self.can_practice, self.pending["question"]["id"])
        question = self.pending["question"]
        strategy = self.pending["strategy"]
        # Step 4 all-entry exposure: showing the same-method face is
        # contact even before begin (and when begin is disabled for a
        # missing image). Idempotent per pending question.
        if self.pending.get("exposure_recorded_for") != question["id"]:
            enriched = self.repo.with_family(question) \
                if hasattr(self.repo, "with_family") else question
            self.training.record_exposure(
                question["id"], revision=question.get("revision", 1),
                source="strategy_practice",
                root_id=getattr(self.repo, "root_id", None),
                entry_point="strategy_practice", shown_scope="options",
                family_key=question_family_key(enriched))
            self.pending["exposure_recorded_for"] = question["id"]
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
            options = self.solutions(question["id"], drafts=drafts)
            matches = [item for item in options if item["link_id"] == selection]
            if not matches:
                matches = [item for item in options
                           if item["strategy_id"] == selection]
            if len(matches) != 1:
                raise ValueError("这个解法没有经过验证适用于本题，或同策略多解无法区分，请按解法重新选择。")
            chosen = matches[0]
            context = {"strategy_id": chosen["strategy_id"], "link_id": chosen["link_id"],
                       "solution_key": chosen.get("solution_key"),
                       "link_revision": chosen.get("link_revision")}
        return self.training.start(question, materials=self.pending["materials"], strategy=context)

    def submit_answer(self, attempt_id, answer, elapsed_ms, *, drafts, timing=None):
        """Grade a same-method attempt only after re-checking the exam lock.

        P0-02: the panel must not call training.submit directly; a session
        opened before the exam started stays ungraded while locked.
        """
        question_id = self._attempt_question_id(attempt_id)
        if question_id is None:
            raise ValueError("这次练习不存在，请重新开始。")
        _require_unlocked(self.can_practice, question_id)
        self.training.save_answer(attempt_id, answer, elapsed_ms, timing=timing)
        self.training.submit(attempt_id)
        return self.result(attempt_id, drafts=drafts)

    def _attempt_question_id(self, attempt_id):
        with self.training._connection() as conn:
            row = conn.execute("SELECT question_id FROM attempts WHERE id=?",
                               (attempt_id,)).fetchone()
        return row["question_id"] if row else None

    def reveal_hint(self, attempt_id, level, *, drafts):
        if self.pending is None:
            raise ValueError("请先开始一道同法练习题。")
        question = self.pending["question"]
        _require_unlocked(self.can_practice, question["id"])
        attempt_question = self._attempt_question_id(attempt_id)
        if attempt_question is not None:
            _require_unlocked(self.can_practice, attempt_question)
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
        attempt_question = self._attempt_question_id(attempt_id)
        if attempt_question is not None and not self.can_practice(attempt_question):
            return []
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
            attempt = conn.execute("SELECT question_id, revision, correct, submitted_at, elapsed_ms FROM attempts "
                                   "WHERE id=?", (attempt_id,)).fetchone()
        context = self.training.attempt_context(attempt_id)
        if attempt and not self.can_practice(attempt["question_id"]):
            return None  # history feedback stays withheld until the exam is submitted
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
            # A5-04/05: revealed only after submission, like the analyses.
            "comparison": (method_comparison(
                self.repo, attempt["question_id"], drafts=drafts,
                selected_strategy_id=context["strategy_id"],
                elapsed_ms=attempt["elapsed_ms"])
                if current.get("revision", 1) == attempt["revision"] else None),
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
                    or not self.can_practice(question["id"])
                    or not self._pool_allowed(question)):
                continue  # never re-present a reserved face in teaching practice
            strategy = (self.repo.get("strategy", row["strategy_id"], drafts=drafts)
                        if row["strategy_id"] else None)
            if not self._prepare(question, strategy, {"id": row["link_id"]}, drafts=drafts):
                continue
            return dict(self.prompt(drafts=drafts), attempt_id=row["id"], selection=row["strategy_id"],
                        hints=self.revealed_hints(row["id"], drafts=drafts))
        return None


class IndependentSelectionService:
    """A5-08: one persisted session for recognition -> selection -> answer.

    The learner picks a first step and its basis before any recommendation
    or verification status is shown. Every verified-applicable strategy for
    the current question revision is an acceptable selection (efficiency is
    reported separately, never as correctness); unverified relations are
    never marked wrong; rejected/inapplicable relations are the only wrong
    selections. Initial and actually-used methods are recorded separately,
    and a correct final answer never erases earlier-stage deviations.
    """

    NO_METHOD = "__none__"

    def __init__(self, repository, training, can_practice, *, rng=None):
        self.repo = repository
        self.training = training
        self.can_practice = can_practice
        self.rng = rng if rng is not None else Random()
        self.method = MethodPracticeService(repository, training, can_practice, rng=self.rng)
        # P0-05: session/short id -> StageTimer for the presented stage.
        # Restart loses the in-memory timer: that stage stays unknown
        # (elapsed 0 = missing), never reconstructed from wall clock.
        self._stage_timers = {}
        self._presentations = {}  # id -> pending presentation record
        self._directed_seen = {}  # (module,family,role) -> drawn ids, no repeats
        self._short_seen = {}  # (module,kind,family,role) -> drawn ids
        self._pool_options_cache = {}

    # ---------- helpers ----------

    def _register_presentation(self, ident, question, source):
        self._stage_timers[ident] = StageTimer(pending=True)
        self._presentations[ident] = {
            "question_id": question["id"], "revision": question.get("revision", 1),
            "source": source, "contacted": False, "operable": False,
            "family_key": question_family_key(
                self.repo.with_family(question)
                if hasattr(self.repo, "with_family") else question)}

    def session_is_locked(self, session_id):
        """Step 5: panel reload re-checks a cached selection session."""
        try:
            row = self._row(session_id)
        except KeyError:
            return True  # gone: cached review must not linger
        return not self.can_practice(row["question_id"])

    def short_is_locked(self, short_id):
        try:
            row = self._short_row(short_id)
        except KeyError:
            return True
        return not self.can_practice(row["question_id"])

    def _record_result(self, row, entry_point, shown_scope):
        question = self.repo.get("question", row["question_id"], drafts=True)
        family = question_family_key(
            self.repo.with_family(question)
            if question and hasattr(self.repo, "with_family") else question) \
            if question else None
        self.training.record_result_exposure(
            row["question_id"], revision=row.get("question_revision", 1),
            entry_point=entry_point, shown_scope=shown_scope,
            family_key=family, root_id=getattr(self.repo, "root_id", None))

    def confirm_presented(self, ident, *, operable=True):
        """Panel confirms actual display. First contact records exposure;
        only an operable face starts active timing. Re-entry is idempotent
        and never double-counts exposure or active time."""
        record = self._presentations.get(ident)
        if record is None:
            return None  # restart/legacy: timing stays unknown, not invented
        timer = self._stage_timers.get(ident)
        if not record["contacted"]:
            record["contacted"] = True
            self.training.record_exposure(
                record["question_id"], revision=record["revision"],
                source=record["source"],
                root_id=getattr(self.repo, "root_id", None),
                family_key=record["family_key"])
            if timer is not None and not operable:
                timer.contact()
        if operable and not record["operable"]:
            record["operable"] = True
            if timer is not None:
                timer.begin()
        elif not operable and record["operable"]:
            record["operable"] = False
            if timer is not None:
                timer.mark_unavailable()
        return {"contacted": record["contacted"], "operable": record["operable"]}

    def _require_operable(self, ident):
        record = self._presentations.get(ident)
        if record is not None and not record["operable"]:
            raise ValueError("题面尚未实际展示或附图缺失不可操作，不能判分。")

    def _row(self, session_id):
        with self.training._connection() as conn:
            row = conn.execute("SELECT * FROM selection_sessions WHERE id=?", (session_id,)).fetchone()
        if not row:
            raise KeyError(session_id)
        return dict(row)

    def _update(self, session_id, **fields):
        fields["updated_at"] = "CURRENT_TIMESTAMP"
        assignments = ", ".join(f"{key}=?" if key != "updated_at" else "updated_at=CURRENT_TIMESTAMP"
                                for key in fields)
        values = [value for key, value in fields.items() if key != "updated_at"]
        with self.training._connection() as conn:
            conn.execute(f"UPDATE selection_sessions SET {assignments} WHERE id=?", (*values, session_id))

    def _links(self, question_id, revision, *, drafts):
        """Current-revision strategy relations, whatever their verification."""
        rows = []
        for row in self.repo.question_strategies(question_id, drafts=drafts):
            link, strategy = row["link"], row["strategy"]
            if link.get("question_revision") != revision or not strategy:
                continue
            rows.append({"link": link, "strategy": strategy})
        return rows

    @staticmethod
    def _statuses(links, question):
        """Shared P0-04 verdict per relation, in selection vocabulary.

        applicable -> accepted, rejected -> rejected, everything else
        (disputed, unverified, contradictory, conflicting pair, stale,
        missing strategy) -> unverified: never judged wrong, never
        recommended.
        """
        return [{"applicable": "accepted", "rejected": "rejected"}.get(bucket, "unverified")
                for bucket in classify_rows(links, question)]

    def _question(self, row, *, drafts):
        question = self.repo.get("question", row["question_id"], drafts=drafts)
        if not question or question.get("revision", 1) != row["question_revision"]:
            raise ValueError("题目或修订已变化，请重新开始。")
        if not self.can_practice(question["id"]):
            raise ValueError("本题属于尚未交卷的模考。")
        return question

    def _pool_allowed(self, question, *, family=None, role=None, allow_reserved=False):
        enriched = self.repo.with_family(question) \
            if hasattr(self.repo, "with_family") else question
        return pool_allowed(enriched, family=family, role=role,
                            allow_reserved=allow_reserved)

    def pool_options(self, module, *, drafts):
        """Directed family/role pools for selection practice: (family, role, n).

        Reserved questions are never counted or offered; only labelled
        gradable questions with strategy relations (the next_session
        pool) count, so the training pool size matches what can draw."""
        from .recognition import label_status
        stamp = self.repo.index_stamp() if hasattr(self.repo, "index_stamp") else None
        key = (stamp, module, drafts) if stamp and stamp[1] else None
        if key is not None and key in self._pool_options_cache:
            return self._pool_options_cache[key]
        counts = {}
        questions = self.repo.search(
            "question", module=module, drafts=drafts, limit=-1,
            matches=lambda item: bool(label_status(item) and is_gradable(item)
                                      and item.get("primary_node_id")))
        for question in questions:
            enriched = self.repo.with_family(question) \
                if hasattr(self.repo, "with_family") else question
            roles = enriched.get("partition_roles") or []
            families = enriched.get("partition_families") or []
            if len(set(families)) != 1 or len(set(roles)) != 1:
                continue
            family, role = families[0], roles[0]
            if role in (None, "reserved"):
                continue
            if not pool_allowed(enriched, family=family, role=role):
                continue
            if not self._links(question["id"], question.get("revision", 1), drafts=drafts):
                continue
            counts[(family, role)] = counts.get((family, role), 0) + 1
        result = tuple(sorted((family, role, n)
                                for (family, role), n in counts.items()))
        if key is not None:
            self._pool_options_cache = {key: result}
        return result

    # ---------- stage 1: recognition ----------

    def start(self, question_id, *, drafts, unseen=False, cohort_id=None, family=None, role=None):
        from uuid import uuid4

        from .recognition import candidate_nodes, label_status, prompt as recognition_prompt

        question = self.repo.get("question", question_id, drafts=drafts)
        if not question or not is_gradable(question) or not question.get("primary_node_id"):
            raise ValueError("本题不可进入独立选法（缺主节点或不可判分）。")
        if label_status(question) is None:
            raise ValueError("本题标签未审核，只能走预览辨型，不进入正式选法统计。")
        if not self.can_practice(question_id):
            raise ValueError("本题属于尚未交卷的模考。")
        if not self._pool_allowed(question, family=family, role=role,
                                  allow_reserved=unseen):
            # Ordinary independent selection must never present a
            # reserved question (burns unseen eligibility); only the
            # unseen-retest entry (unseen=True) may draw reserved.
            raise ValueError("本题为保留题或不在所选题池，普通独立选法不呈现；保留题只走未见复测。")
        if unseen and self.training.unseen_reason(
                self.repo.with_family(question) if hasattr(self.repo, "with_family")
                else question, root_id=getattr(self.repo, "root_id", None)) is not None:
            raise ValueError("本题题族未知或已曝光，不能标为未见。")
        module = question["module"]
        nodes = {entry["meta"]["id"]: entry["meta"] for entry in
                 self.repo.search("node", module=module, drafts=drafts, limit=-1)}
        reference = nodes.get(question["primary_node_id"])
        if reference is None:
            node = self.repo.get("node", question["primary_node_id"], drafts=drafts)
            reference = node["meta"] if node else None
            if reference:
                nodes = {**nodes, reference["id"]: reference}
        if not reference or reference.get("status") == "deprecated":
            raise ValueError("主节点不可用。")
        candidates = candidate_nodes(nodes, reference, question.get("related_node_ids"), self.rng)
        if not candidates:
            raise ValueError("没有足够的易混候选模型。")
        group, materials = question_materials(self.repo, question, drafts=drafts)
        if (question.get("group_id") and not group) or any(item is None for item in materials.values()):
            raise ValueError("必要材料缺失。")
        links = self._links(question_id, question.get("revision", 1), drafts=drafts)
        strategy_counts = {}
        for row in links:
            strategy_counts[row["strategy"]["id"]] = \
                strategy_counts.get(row["strategy"]["id"], 0) + 1
        options = []
        for row in links:
            first_step = (row["strategy"].get("steps")
                          or [row["strategy"]["title"]])[0]
            if strategy_counts[row["strategy"]["id"]] > 1:
                first_step += f"（解法 {row['link'].get('solution_key') or row['link']['id']}）"
            options.append({"strategy_id": row["strategy"]["id"],
                            "link_id": row["link"]["id"],
                            "solution_key": row["link"].get("solution_key"),
                            "link_revision": row["link"].get("revision"),
                            "first_step": first_step})
        self.rng.shuffle(options)
        session_id = uuid4().hex
        import json as _json
        with self.training._connection() as conn:
            conn.execute("""INSERT INTO selection_sessions(id,question_id,question_revision,module,stage,
                            candidate_nodes,candidate_strategies,reference_node_id,unseen,cohort_id)
                            VALUES (?,?,?,?, 'recognition',?,?,?,?,?)""",
                         (session_id, question_id, question.get("revision", 1), module,
                          _json.dumps(candidates, ensure_ascii=False),
                          _json.dumps(options, ensure_ascii=False), reference["id"],
                          int(bool(unseen)), cohort_id))
        # Step 3/4: creation is neither exposure nor timing; the panel
        # confirms actual display (confirm_presented) after rendering.
        self._register_presentation(session_id, question, "independent_selection")
        face = recognition_prompt(question, materials.values(), candidates)
        return {"session_id": session_id, "stage": "recognition", "presented": False, "question_id": question_id,
                "body": face["body"], "assets": face["assets"], "candidates": face["candidates"]}

    def next_session(self, module, *, drafts, unseen_only=False, cohort_id=None,
                     family=None, role=None):
        """Draw one labelled gradable question that has strategy relations.

        Ordinary selection excludes reserved questions fail-closed;
        only unseen_only (未见复测) may draw them. A directed
        family/role pool (e.g. 承上启下 training 5) draws only that
        pool, never repeats within the session, and returns None when
        exhausted instead of falling back to other questions."""
        from .recognition import label_status
        questions = self.repo.search("question", module=module, drafts=drafts, limit=-1,
                                     matches=lambda item: bool(label_status(item) and is_gradable(item)
                                                               and item.get("primary_node_id")))
        self.rng.shuffle(questions)
        root_id = getattr(self.repo, "root_id", None)
        directed = family is not None or role is not None
        seen = self._directed_seen.setdefault((module, family, role), set()) \
            if directed and not unseen_only else set()
        unseen_snapshot = self.training.unseen_snapshot(root_id=root_id) \
            if unseen_only else None
        for question in questions:
            if question["id"] in seen:
                continue
            if not self._pool_allowed(question, family=family, role=role,
                                      allow_reserved=unseen_only):
                continue
            if not self.can_practice(question["id"]):
                continue
            if unseen_only and self.training.unseen_reason(
                    self.repo.with_family(question)
                    if hasattr(self.repo, "with_family") else question,
                    root_id=root_id, snapshot=unseen_snapshot) is not None:
                # Unknown family, seen question/family/content all excluded;
                # an empty pool returns None, never falls back to practice.
                continue
            if not self._links(question["id"], question.get("revision", 1), drafts=drafts):
                continue
            try:
                view = self.start(question["id"], drafts=drafts, unseen=unseen_only,
                                  cohort_id=cohort_id, family=family, role=role)
            except ValueError:
                continue
            seen.add(question["id"])
            return view
        return None

    def _pop_stage_timing(self, session_id):
        """Measured split for the finished stage, or unknown after restart."""
        timer = self._stage_timers.pop(session_id, None)
        return timer.snapshot() if timer else unknown_timing()

    # P0-05 panel hooks: pause is the learner's, unavailable is the face
    # not being operable (page away / locked); neither counts as active.
    def pause_timing(self, session_id):
        timer = self._stage_timers.get(session_id)
        return timer.pause() if timer else None

    def resume_timing(self, session_id):
        timer = self._stage_timers.get(session_id)
        return timer.resume() if timer else None

    def mark_unavailable(self, session_id):
        timer = self._stage_timers.get(session_id)
        return timer.mark_unavailable() if timer else None

    def mark_available(self, session_id):
        timer = self._stage_timers.get(session_id)
        return timer.mark_available() if timer else None

    def stage_timing(self, session_id):
        timer = self._stage_timers.get(session_id)
        return timer.snapshot() if timer else unknown_timing()

    def submit_recognition(self, session_id, choice, rationale="", *, drafts, confidence=None,
                           reveal=True):
        import json as _json
        from uuid import uuid4

        from .recognition import label_status

        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] == "recognition":
            self._require_operable(session_id)
        if row["stage"] != "recognition":
            return self._recognition_result(row, reveal=reveal)
        question = self._question(row, drafts=drafts)
        candidates = [tuple(item) for item in _json.loads(row["candidate_nodes"])]
        if type(choice) is not int or not 0 <= choice < len(candidates):
            raise ValueError("请先选择一个模型。")
        if confidence is not None and confidence not in {1, 2, 3}:
            raise ValueError("信心须为 1/2/3。")
        selected_id, selected_title = candidates[choice]
        reference_id = row["reference_node_id"]
        reference_title = dict(candidates)[reference_id]
        event_id = uuid4().hex
        correct = int(selected_id == reference_id)
        timing = self._pop_stage_timing(session_id)
        with self.training._connection() as conn:
            conn.execute("""INSERT INTO recognition_events(id,question_id,question_revision,module,
                            candidate_nodes,selected_node_id,reference_node_id,reference_title,
                            verification,source_status,rationale,correct,elapsed_ms,
                            active_ms,paused_ms,unavailable_ms)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (event_id, row["question_id"], row["question_revision"], row["module"],
                          canonical_candidates(candidates), selected_id, reference_id, reference_title,
                          label_status(question), question["status"], rationale.strip()[:400], correct,
                          timing["active_ms"] or 0, timing["active_ms"],
                          timing["paused_ms"], timing["unavailable_ms"]))
        self._stage_timers[session_id] = StageTimer()  # selection stage presented
        self._update(session_id, stage="selection", recognition_event_id=event_id,
                     selected_node_id=selected_id, recognition_correct=correct,
                     recognition_rationale=rationale.strip()[:400], confidence=confidence)
        return self._recognition_result(self._row(session_id), reveal=reveal)

    def _recognition_result(self, row, *, reveal=True):
        import json as _json
        options = _json.loads(row["candidate_strategies"])
        result = {"session_id": row["id"], "stage": row["stage"],
                  "selected_node_id": row["selected_node_id"],
                  # First steps only: no titles-as-recommendation, no verification.
                  "first_step_options": [{"strategy_id": item["strategy_id"],
                                          "link_id": item.get("link_id"),
                                          "solution_key": item.get("solution_key"),
                                          "first_step": item["first_step"]} for item in options]
                                        + [{"strategy_id": self.NO_METHOD, "link_id": None,
                                            "solution_key": None,
                                            "first_step": "不用套路，按常规解法第一步"}]}
        if reveal:
            result["recognition_correct"] = bool(row["recognition_correct"])
            result["reference_node_id"] = row["reference_node_id"]
        else:
            # P0-3 continuous training: correctness stays hidden until review,
            # so it cannot hint the selection stage.
            result["recognition_correct"] = None
            result["reference_node_id"] = None
            result["deferred"] = True
        return result

    def finish_recognition_only(self, session_id):
        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] == "recognition_only":
            return self.review(session_id)
        if row["attempt_id"]:
            raise ValueError("已开始作答，不能改为只辨型。")
        self._stage_timers.pop(session_id, None)
        self._update(session_id, stage="recognition_only", outcome="completed",
                     deviation_recognition=int(not row["recognition_correct"])
                     if row["recognition_correct"] is not None else None)
        return self.review(session_id)

    # ---------- stage 2: selection ----------

    def submit_selection(self, session_id, strategy_id, rationale="", *, drafts):
        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] in {"solving", "completed"}:
            return self._selection_result(row, drafts=drafts)
        if row["stage"] != "selection":
            raise ValueError("请先完成辨型。")
        question = self._question(row, drafts=drafts)
        links = self._links(row["question_id"], row["question_revision"], drafts=drafts)
        statuses = self._statuses(links, question)
        accepted = [item for item, status in zip(links, statuses) if status == "accepted"]
        recommendation = recommendation_link = recommendation_solution = None
        if accepted:
            best = sorted(accepted, key=lambda item: (LINK_ORDER.get(item["link"]["role"], 2),
                                                      item["strategy"]["id"],
                                                      item["link"].get("solution_key") or "",
                                                      item["link"]["id"]))[0]
            recommendation = best["strategy"]["id"]
            recommendation_link = best["link"]["id"]
            recommendation_solution = best["link"].get("solution_key")
        solution_key = link_revision = None
        if strategy_id == self.NO_METHOD:
            status, correct, link_id, first_step = "no_method", None, None, "常规解法"
            efficiency = "未选套路；效率不评价"
            if not accepted:
                status = "no_recommendation"
        else:
            # P0-03: a link_id choice binds that exact relation (same
            # strategy, different solution_key/role never collapses to the
            # first row); a bare strategy_id stays legacy-ambiguous.
            chosen_rows = [(item, status) for item, status in zip(links, statuses)
                           if item["link"]["id"] == strategy_id]
            if not chosen_rows:
                chosen_rows = [(item, status) for item, status in zip(links, statuses)
                               if item["strategy"]["id"] == strategy_id]
            if not chosen_rows:
                raise ValueError("该第一步不属于本题当前修订的候选。")
            chosen = chosen_rows[0][0]
            strategy_id = chosen["strategy"]["id"]
            chosen_statuses = {status for _, status in chosen_rows}
            # A bare strategy_id naming several links cannot be
            # disambiguated: verdict and identity stay unknown, never
            # bound to the first row the learner did not pick.
            ambiguous = len(chosen_rows) > 1
            status = (chosen_statuses.pop()
                      if len(chosen_statuses) == 1 and not ambiguous
                      else "unverified")
            correct = {"accepted": 1, "rejected": 0}.get(status)  # unverified -> None, never wrong
            link_id = None if ambiguous else chosen["link"]["id"]
            solution_key = None if ambiguous else chosen["link"].get("solution_key")
            link_revision = None if ambiguous else chosen["link"].get("revision")
            first_step = (chosen["strategy"].get("steps") or [chosen["strategy"]["title"]])[0]
            if status == "accepted":
                efficiency = ("已核优先关系；个人效率仍需实测" if chosen["link"]["role"] == "preferred"
                              else "已核可用（非优先关系）；效率单独评价，不影响对错")
            elif status == "unverified":
                efficiency = "关系未核实，效率与适用性均未知"
            else:
                efficiency = "该关系已核为不适用"
        timing = self._pop_stage_timing(session_id)
        self._update(session_id, stage="solving",
                     selection_active_ms=timing["active_ms"],
                     selection_paused_ms=timing["paused_ms"],
                     selection_unavailable_ms=timing["unavailable_ms"],
                     initial_strategy_id=None if strategy_id == self.NO_METHOD else strategy_id,
                     initial_link_id=link_id, initial_solution_key=solution_key,
                     initial_link_revision=link_revision, first_step=first_step,
                     selection_rationale=rationale.strip()[:400], selection_status=status,
                     selection_correct=correct, efficiency_note=efficiency,
                     recommendation=recommendation,
                     recommendation_link_id=recommendation_link,
                     recommendation_solution_key=recommendation_solution,
                     actual_strategy_id=None if strategy_id == self.NO_METHOD else strategy_id,
                     actual_link_id=link_id, actual_solution_key=solution_key,
                     actual_link_revision=link_revision)
        self._stage_timers[session_id] = StageTimer()  # solving stage presented
        return self._selection_result(self._row(session_id), drafts=drafts)

    def _selection_result(self, row, *, drafts):
        accepted_titles = []
        if row["recommendation"]:
            strategy = self.repo.get("strategy", row["recommendation"], drafts=drafts)
            accepted_titles = [strategy["title"]] if strategy else []
        return {"session_id": row["id"], "stage": row["stage"],
                "selection_status": row["selection_status"],
                "selection_correct": None if row["selection_correct"] is None else bool(row["selection_correct"]),
                "initial_strategy_id": row["initial_strategy_id"], "first_step": row["first_step"],
                "efficiency_note": row["efficiency_note"],
                "recommendation_strategy_id": row["recommendation"],
                "recommendation_link_id": row.get("recommendation_link_id"),
                "recommendation_solution_key": row.get("recommendation_solution_key"),
                "recommendation_titles": accepted_titles,
                "no_reliable_recommendation": row["recommendation"] is None}

    def finish_selection_only(self, session_id):
        """P0-3 short practice: stop after choosing the first step.

        No attempt, mistake record, or whole-question score is created;
        recognition/selection deviations stay separately reviewable.
        """
        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] == "completed" and not row["attempt_id"]:
            self._record_result(row, "selection_result", "analysis")
            return self.review(session_id)
        if row["attempt_id"]:
            raise ValueError("已开始作答，不能改为只选第一步。")
        if row["stage"] != "solving":
            raise ValueError("请先完成选法。")
        self._stage_timers.pop(session_id, None)
        self._update(session_id, stage="completed", outcome="completed",
                     deviation_recognition=int(not row["recognition_correct"]),
                     deviation_selection=None if row["selection_correct"] is None
                     else int(not row["selection_correct"]),
                     deviation_execution=None)
        self._record_result(row, "selection_result", "analysis")
        return self.review(session_id)

    # ---------- stage 3: solve ----------

    def begin_solve(self, session_id, *, drafts, feedback_seen=False):
        row = self._row(session_id)
        # P0-02: an attempt opened before the exam started is still locked;
        # check before marking feedback seen or handing the attempt back.
        _require_unlocked(self.can_practice, row["question_id"])
        if feedback_seen and not row["hinted"]:
            # Continuing after seeing selection feedback is hinted solving.
            self._update(session_id, hinted=1)
            row = self._row(session_id)
        if row["attempt_id"]:
            if feedback_seen:
                self.training.mark_feedback_seen(row["attempt_id"])
            return row["attempt_id"]
        if row["stage"] != "solving":
            raise ValueError("请先完成选法。")
        question = self._question(row, drafts=drafts)
        group, materials = question_materials(self.repo, question, drafts=drafts)
        attempt_id = self.training.start(
            question, materials=list(materials.values()),
            recognition=row["recognition_event_id"],
            strategy={"strategy_id": row["actual_strategy_id"], "link_id": row["actual_link_id"],
                      "solution_key": row.get("actual_solution_key"),
                      "link_revision": row.get("actual_link_revision")})
        if feedback_seen:
            # P0-01: feedback-seen solving is hinted in attempt_context too,
            # so method statistics cannot count it as independent.
            self.training.mark_feedback_seen(attempt_id)
        self._update(session_id, attempt_id=attempt_id)
        return attempt_id

    def reveal_hint(self, session_id, level, *, drafts):
        row = self._row(session_id)
        attempt_id = self.begin_solve(session_id, drafts=drafts)
        self.method.pending = {"question": self._question(row, drafts=drafts),
                               "strategy": {}, "link": None, "materials": []}
        hint = self.method.reveal_hint(attempt_id, level, drafts=drafts)
        self._update(session_id, hinted=1)
        return hint

    def set_actual_method(self, session_id, strategy_id, *, drafts, reason=""):
        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] != "solving":
            raise ValueError("当前阶段不能更改实际方法。")
        solution_key = link_revision = None
        if strategy_id == self.NO_METHOD:
            link_id, actual = None, None
        else:
            links = self._links(row["question_id"], row["question_revision"], drafts=drafts)
            chosen = next((item for item in links if item["link"]["id"] == strategy_id), None)
            if chosen is None:
                matches = [item for item in links if item["strategy"]["id"] == strategy_id]
                chosen = matches[0] if len(matches) == 1 else None
            if chosen is None:
                raise ValueError("实际方法不属于本题当前修订的候选，或同策略多解无法区分，请按第一步重新选择。")
            link_id, actual = chosen["link"]["id"], chosen["strategy"]["id"]
            solution_key = chosen["link"].get("solution_key")
            link_revision = chosen["link"].get("revision")
        changed = (actual, link_id) != (row["actual_strategy_id"], row["actual_link_id"])
        self._update(session_id, actual_strategy_id=actual, actual_link_id=link_id,
                     actual_solution_key=solution_key,
                     actual_link_revision=link_revision)
        if changed:
            with self.training._connection() as conn:
                conn.execute("""INSERT INTO selection_change_events
                    (session_id,initial_strategy_id,from_strategy_id,to_strategy_id,reason,
                     initial_link_id,from_link_id,to_link_id,
                     initial_solution_key,from_solution_key,to_solution_key)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (session_id, row["initial_strategy_id"], row["actual_strategy_id"],
                     actual, reason.strip()[:400], row["initial_link_id"],
                     row["actual_link_id"], link_id, row.get("initial_solution_key"),
                     row.get("actual_solution_key"), solution_key))
        if row["attempt_id"]:
            self.training.set_attempt_strategy(row["attempt_id"], actual, link_id,
                                               solution_key, link_revision)
        return {"initial_strategy_id": row["initial_strategy_id"],
                "initial_link_id": row["initial_link_id"],
                "initial_solution_key": row.get("initial_solution_key"),
                "actual_strategy_id": actual, "actual_link_id": link_id,
                "actual_solution_key": solution_key,
                "changed": changed, "change_reason": reason.strip()[:400]}

    def submit_answer(self, session_id, answer, elapsed_ms=0, *, drafts,
                      actual_strategy_id=None, confirmed_reason=None, change_reason="",
                      timing=None):
        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] == "completed":
            return self.review(session_id)
        if actual_strategy_id is not None:
            self.set_actual_method(session_id, actual_strategy_id, drafts=drafts,
                                   reason=change_reason)
            row = self._row(session_id)
        attempt_id = self.begin_solve(session_id, drafts=drafts)
        solving = self._pop_stage_timing(session_id)
        if timing is None and not elapsed_ms and solving["timing_status"] == "measured":
            timing = solving  # panel gave no time: use the stage split
        self.training.save_answer(attempt_id, answer, elapsed_ms, timing=timing)
        result = self.training.submit(attempt_id)
        correct = bool(result["correct"])
        deviation_execution = None
        if not correct:
            # Method accepted but answer wrong -> execution (calc/reading).
            # Selection already wrong/unverified -> execution stays unknown.
            deviation_execution = 1 if row["selection_status"] == "accepted" else None
        else:
            deviation_execution = 0
        self._update(session_id, stage="completed", outcome="completed",
                     answer_correct=int(correct),
                     deviation_recognition=int(not row["recognition_correct"]),
                     deviation_selection=None if row["selection_correct"] is None
                     else int(not row["selection_correct"]),
                     deviation_execution=deviation_execution,
                     confirmed_reason=(confirmed_reason or "").strip()[:200] or None)
        review = self.review(session_id)
        review["answers"] = result["answers"]
        return review

    def abandon_session(self, session_id, outcome="exited"):
        """Skip/exit keeps the frozen cohort denominator; never scored wrong."""
        if outcome not in ("skipped", "exited"):
            raise ValueError("未完成结局须为 skipped/exited。")
        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] == "completed" or row.get("outcome") == "completed":
            return self.review(session_id)
        self._stage_timers.pop(session_id, None)
        self._presentations.pop(session_id, None)  # unshown: no exposure
        with self.training._connection() as conn:
            conn.execute("UPDATE selection_sessions SET outcome=?, "
                         "exited_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                         (outcome, session_id))
        return self.review(session_id)

    def confirm_reason(self, session_id, reason):
        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        self._update(session_id, confirmed_reason=reason.strip()[:200])
        return self.review(session_id)

    # ---------- P0-3 short practice (no attempt / mistake / whole score) ----------

    SHORT_KINDS = ("recognition", "conditions", "first_step", "reject_misuse")

    def start_short(self, question_id, kind, *, drafts, reveal="immediate",
                    family=None, role=None):
        """One short judgment only; options never carry the verdict."""
        import json as _json
        from uuid import uuid4

        from .recognition import candidate_nodes, label_status, prompt as recognition_prompt

        if kind not in self.SHORT_KINDS:
            raise ValueError(f"未知短练类型：{kind}")
        if reveal not in {"immediate", "deferred"}:
            raise ValueError("reveal 须为 immediate/deferred。")
        question = self.repo.get("question", question_id, drafts=drafts)
        if not question or not is_gradable(question) or not question.get("primary_node_id"):
            raise ValueError("本题不可进入短练（缺主节点或不可判分）。")
        if label_status(question) is None:
            raise ValueError("本题标签未审核，只能走预览辨型，不进入正式短练统计。")
        if not self.can_practice(question_id):
            raise ValueError("本题属于尚未交卷的模考。")
        if not self._pool_allowed(question, family=family, role=role):
            raise ValueError("本题为保留题或不在所选题池，短练不呈现；保留题只走未见复测。")
        group, materials = question_materials(self.repo, question, drafts=drafts)
        if (question.get("group_id") and not group) or any(item is None for item in materials.values()):
            raise ValueError("必要材料缺失。")
        links = self._links(question_id, question.get("revision", 1), drafts=drafts)
        if kind == "recognition":
            nodes = {entry["meta"]["id"]: entry["meta"] for entry in
                     self.repo.search("node", module=question["module"], drafts=drafts, limit=-1)}
            reference = nodes.get(question["primary_node_id"])
            if not reference or reference.get("status") == "deprecated":
                raise ValueError("主节点不可用。")
            candidates = candidate_nodes(nodes, reference, question.get("related_node_ids"), self.rng)
            if not candidates:
                raise ValueError("没有足够的易混候选模型。")
            options = [{"key": node_id, "label": title,
                        "verdict": node_id == reference["id"]} for node_id, title in candidates]
            body = recognition_prompt(question, materials.values(), candidates)["body"]
        else:
            if not links:
                raise ValueError("本题没有策略关系，不能做该短练。")
            statuses = self._statuses(links, question)
            if kind == "reject_misuse" and "rejected" not in statuses:
                raise ValueError("本题没有已核不适用关系，不能做只拒绝误用短练。")
            options = []
            for item, status in zip(links, statuses):
                strategy = item["strategy"]
                if kind == "conditions":
                    label = "；".join(item["link"].get("matched_conditions", ())
                                      or strategy.get("conditions", ())) or "（条件未登记）"
                elif kind == "first_step":
                    label = (strategy.get("steps") or [strategy["title"]])[0]
                else:
                    label = (strategy.get("steps") or [strategy["title"]])[0]
                verdict = {"accepted": True, "rejected": False}.get(status)
                if kind == "reject_misuse":
                    verdict = {"rejected": True, "accepted": False}.get(status)
                options.append({"key": item["link"]["id"], "strategy_id": strategy["id"],
                                "label": label, "verdict": verdict, "status": status})
            if kind == "first_step":
                options.append({"key": self.NO_METHOD, "label": "不用套路，按常规解法第一步",
                                "verdict": None, "status": "no_method"})
            self.rng.shuffle(options)
            body, _assets = face(question, list(materials.values()))
        short_id = uuid4().hex
        self._register_presentation(short_id, question, f"short_{kind}")
        with self.training._connection() as conn:
            conn.execute("""INSERT INTO short_practice_sessions
                (id,question_id,question_revision,module,kind,stage,reveal,options)
                VALUES (?,?,?,?,?,'open',?,?)""",
                (short_id, question_id, question.get("revision", 1), question["module"],
                 kind, reveal, _json.dumps(options, ensure_ascii=False)))
        return {"short_id": short_id, "kind": kind, "presented": False, "question_id": question_id,
                "body": body, "options": [{"key": item["key"], "label": item["label"]}
                                          for item in options]}

    def next_short(self, module, kind, *, drafts, reveal="immediate",
                   family=None, role=None):
        from .recognition import label_status
        questions = self.repo.search("question", module=module, drafts=drafts, limit=-1,
                                     matches=lambda item: bool(label_status(item) and is_gradable(item)
                                                               and item.get("primary_node_id")))
        self.rng.shuffle(questions)
        directed = family is not None or role is not None
        seen = self._short_seen.setdefault((module, kind, family, role), set()) \
            if directed else set()
        for question in questions:
            if question["id"] in seen:
                continue  # directed pool: never repeat within session
            if not self._pool_allowed(question, family=family, role=role):
                continue  # reserved never enters short practice
            if not self.can_practice(question["id"]):
                continue
            try:
                view = self.start_short(question["id"], kind, drafts=drafts,
                                        reveal=reveal, family=family, role=role)
            except ValueError:
                continue
            seen.add(question["id"])
            return view
        return None  # directed pool exhausted: no fallback, no cycling

    def _short_row(self, short_id):
        with self.training._connection() as conn:
            row = conn.execute("SELECT * FROM short_practice_sessions WHERE id=?",
                               (short_id,)).fetchone()
        if not row:
            raise KeyError(short_id)
        return dict(row)

    def _short_result(self, row, *, reveal):
        result = {"short_id": row["id"], "kind": row["kind"], "stage": row["stage"],
                  "question_id": row["question_id"], "choice": row["choice"],
                  "timing": row_timing(row), "attempt_id": None}
        if reveal:
            # Step 5: explanation shown = analysis-scope exposure;
            # deferred (reveal=False) records nothing yet.
            self._record_result(row, "short_result", "analysis")
            result["correct"] = None if row["correct"] is None else bool(row["correct"])
            result["explanation"] = row["explanation"]
        else:
            result["correct"] = None
            result["explanation"] = None
            result["deferred"] = True
        return result

    def submit_short(self, short_id, choice, rationale="", *, drafts):
        import json as _json
        row = self._short_row(short_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] == "open":
            self._require_operable(short_id)
        if row["stage"] != "open":
            return self._short_result(row, reveal=row["reveal"] == "immediate"
                                      or row["stage"] == "revealed")
        question = self.repo.get("question", row["question_id"], drafts=drafts)
        if not question or question.get("revision", 1) != row["question_revision"]:
            raise ValueError("题目或修订已变化，请重新开始。")
        if not self.can_practice(row["question_id"]):
            raise ValueError("本题属于尚未交卷的模考。")
        options = _json.loads(row["options"])
        chosen = next((item for item in options if item["key"] == choice), None)
        if chosen is None:  # legacy callers chose by strategy_id
            matches = [item for item in options if item.get("strategy_id") == choice]
            chosen = matches[0] if len(matches) == 1 else None
        if chosen is None:
            raise ValueError("请先作出选择。")
        verdict = chosen["verdict"]
        if verdict is None:
            explanation = "该选项关系未核实（或为常规解法），不判对错，也不计入整题分。"
        elif verdict:
            explanation = "判断成立。短练只评价这一步，不建作答记录。"
        else:
            explanation = "判断不成立。短练只评价这一步，不建错题或整题分。"
        timing = self._pop_stage_timing(short_id)
        with self.training._connection() as conn:
            conn.execute("""UPDATE short_practice_sessions
                SET stage='submitted', choice=?, correct=?, rationale=?, explanation=?,
                    active_ms=?, paused_ms=?, unavailable_ms=?,
                    updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                (choice, None if verdict is None else int(verdict),
                 rationale.strip()[:400], explanation, timing["active_ms"],
                 timing["paused_ms"], timing["unavailable_ms"], short_id))
        row = self._short_row(short_id)
        return self._short_result(row, reveal=row["reveal"] == "immediate")

    def reveal_short(self, short_id):
        row = self._short_row(short_id)
        _require_unlocked(self.can_practice, row["question_id"])
        if row["stage"] == "open":
            raise ValueError("请先提交短练判断。")
        if row["stage"] == "submitted":
            with self.training._connection() as conn:
                conn.execute("""UPDATE short_practice_sessions SET stage='revealed',
                    updated_at=CURRENT_TIMESTAMP WHERE id=?""", (short_id,))
            row = self._short_row(short_id)
        return self._short_result(row, reveal=True)

    # ---------- review / resume ----------

    def review(self, session_id):
        row = self._row(session_id)
        _require_unlocked(self.can_practice, row["question_id"])
        with self.training._connection() as conn:
            event = conn.execute("SELECT active_ms,paused_ms,unavailable_ms FROM recognition_events "
                                 "WHERE id=?", (row["recognition_event_id"],)).fetchone() \
                if row["recognition_event_id"] else None
            attempt = conn.execute("SELECT active_ms,paused_ms,unavailable_ms FROM attempts "
                                   "WHERE id=?", (row["attempt_id"],)).fetchone() \
                if row["attempt_id"] else None
            changes = [dict(item) for item in conn.execute(
                """SELECT initial_strategy_id, from_strategy_id, to_strategy_id, reason, created_at,
                          initial_link_id, from_link_id, to_link_id,
                          initial_solution_key, from_solution_key, to_solution_key
                   FROM selection_change_events WHERE session_id=? ORDER BY id""",
                (session_id,)).fetchall()]
        def flag(value):
            return None if value is None else bool(value)
        return {"session_id": row["id"], "stage": row["stage"], "question_id": row["question_id"],
                "question_revision": row["question_revision"],
                "recognition_correct": flag(row["recognition_correct"]),
                "selected_node_id": row["selected_node_id"], "reference_node_id": row["reference_node_id"],
                "selection_status": row["selection_status"],
                "selection_correct": flag(row["selection_correct"]),
                "initial_strategy_id": row["initial_strategy_id"],
                "initial_link_id": row["initial_link_id"],
                "initial_solution_key": row.get("initial_solution_key"),
                "initial_link_revision": row.get("initial_link_revision"),
                "actual_strategy_id": row["actual_strategy_id"],
                "actual_link_id": row["actual_link_id"],
                "actual_solution_key": row.get("actual_solution_key"),
                "actual_link_revision": row.get("actual_link_revision"),
                "method_changed": (row["actual_strategy_id"], row["actual_link_id"])
                != (row["initial_strategy_id"], row["initial_link_id"]),
                "first_step": row["first_step"], "efficiency_note": row["efficiency_note"],
                "recommendation_strategy_id": row["recommendation"],
                "recommendation_link_id": row.get("recommendation_link_id"),
                "recommendation_solution_key": row.get("recommendation_solution_key"),
                "hinted": bool(row["hinted"]), "attempt_id": row["attempt_id"],
                "answer_correct": flag(row["answer_correct"]),
                "deviations": {"recognition": flag(row["deviation_recognition"]),
                               "selection": flag(row["deviation_selection"]),
                               "execution": flag(row["deviation_execution"])},
                "confirmed_reason": row["confirmed_reason"],
                "cohort_id": row.get("cohort_id"), "outcome": row.get("outcome"),
                # P0-05: each stage split separately; legacy/missing = unknown.
                "timing": {"recognition": row_timing(event),
                           "selection": row_timing(row, prefix="selection_"),
                           "solving": row_timing(attempt)},
                "change_events": changes,
                "change_reason": changes[-1]["reason"] if changes else "",
                "short_kind": ("first_step" if row["stage"] == "completed"
                               and not row["attempt_id"] else None)}

    def resume(self, session_id, *, drafts):
        row = self._row(session_id)
        self._question(row, drafts=drafts)
        result = self.review(session_id)
        if row["stage"] == "selection":
            result.update(self._recognition_result(row))
        elif row["stage"] == "solving":
            result.update(self._selection_result(row, drafts=drafts))
        return result

    def unfinished(self, *, drafts):
        with self.training._connection() as conn:
            rows = conn.execute("""SELECT id FROM selection_sessions
                                   WHERE stage IN ('recognition','selection','solving')
                                   ORDER BY created_at DESC, rowid DESC LIMIT 20""").fetchall()
        for row in rows:
            try:
                return self.resume(row["id"], drafts=drafts)
            except (ValueError, KeyError):
                continue
        return None


def canonical_candidates(candidates):
    from ..repository import canonical
    return canonical([list(item) for item in candidates])
