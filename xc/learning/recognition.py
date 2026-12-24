"""Model identification reconciled with curated question-to-knowledge links."""
import json
from random import Random
from time import monotonic
from uuid import uuid4

from ..projections import is_gradable, question_family_key
from ..repository import canonical
from .exercises import question_materials
from .timing import StageTimer, row_timing, unknown_timing

# Keep in sync with scripts/validation.py: a question stays in its source module
# while only this whitelisted pair may point at another module's primary node.
CROSS_MODULE_PRIMARY = frozenset({("general_knowledge", "political_theory")})


def label_status(question, *, preview=False):
    """Reviewed labels, original drafts, or (explicit preview only) exam drafts.

    A5-06: exam+draft labels are unreviewed candidates. They are usable only
    in the explicitly enabled preview mode, whose results stay in-session and
    never enter formal statistics or promote the question status.
    """
    if question["status"] in {"published", "verified"}:
        return "reviewed"
    if question["status"] == "draft":
        source_type = (question.get("source") or {}).get("type")
        if source_type == "original":
            return "draft_original"
        if preview and source_type == "exam" and question.get("primary_node_id") \
                and question.get("classification_status") != "unclassified":
            return "preview_exam_draft"
    return None


def candidate_nodes(nodes, reference, related, rng):
    # Prefer nearby models. A secondary association may be another valid
    # approach, so it is never offered as a wrong answer.
    exclusions = {reference["id"], *(related or [])}
    titles = {reference["title"]}
    alternatives = []
    ranked = sorted(nodes.values(), key=lambda node: (
        node.get("model_id") != reference.get("model_id"),
        node.get("category_id") != reference.get("category_id"),
        node["id"],
    ))
    for node in ranked:
        if node["id"] in exclusions or node["title"] in titles:
            continue
        alternatives.append((node["id"], node["title"]))
        titles.add(node["title"])
        if len(alternatives) == 3:
            break
    if not alternatives:
        return ()
    candidates = [(reference["id"], reference["title"]), *alternatives]
    rng.shuffle(candidates)
    return tuple(candidates)


def prompt(question, materials, candidates):
    """Only the question face and unmarked candidate choices reach the UI."""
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
    return {
        "body": "\n\n".join(lines),
        "assets": tuple(sorted(assets)),
        "candidates": tuple(title for _, title in candidates),
        "draft": question["status"] != "published",
        "preview": label_status(question, preview=True) == "preview_exam_draft",
    }


def pool_allowed(question, *, family=None, role=None, allow_reserved=False):
    """Fail-closed partition gate shared by presentation entries.

    A reserved question must never be presented by teaching or
    ordinary selection entries (presentation records exposure and
    would burn its unseen eligibility); only the unseen-retest
    entry passes allow_reserved=True. A family/role directed pool
    additionally requires unambiguous single-family membership
    with every registry entry in exactly that family and role;
    unknown or multi-family membership is excluded, never guessed."""
    roles = question.get("partition_roles") or []
    if "reserved" in roles and not allow_reserved:
        return False
    if family is None and role is None:
        return True
    families = question.get("partition_families") or []
    if not roles or len(roles) != len(families):
        # with_family lists families de-duplicated; pair checks use
        # the uniform-membership rule below instead of zipping.
        if not roles or not families:
            return False
    if len(set(families)) != 1:
        return False
    if family is not None and families[0] != family:
        return False
    if role is not None and any(entry != role for entry in roles):
        return False
    return True



class RecognitionService:
    def __init__(self, repository, training, can_practice, *, rng=None):
        self.repo = repository
        self.training = training
        self.can_practice = can_practice
        self.rng = rng if rng is not None else Random()
        self.pending = None
        self.pending_preview = False
        self.seen = {}
        self._pool_options_cache = {}
        # A5-07 session state: mode/timing/outcomes stay in-session; only a
        # submitted formal judgment writes recognition_events (never an
        # empty attempt for skip/pause/timeout/abandon short practice).
        self.mode = "independent"
        self.timed = True
        self.limit_s = None
        self._timer = None  # P0-05 active/paused/unavailable split
        self.outcomes = []
        self.deferred = []
        self.confidences = {}

    def discard(self):
        self.pending = None
        self.pending_preview = False
        self._timer = None

    @property
    def paused_at(self):
        # Legacy panel check (is None / is not None); stamp is monotonic.
        return self._timer.paused_since if self._timer else None

    @property
    def paused_total(self):
        return self._timer.paused_total_s if self._timer else 0.0

    def timing(self):
        return self._timer.snapshot() if self._timer else unknown_timing()

    def elapsed_ms(self):
        # Effective time only: paused/unavailable buckets never count.
        return self._timer.elapsed_ms if self._timer else 0

    def pause(self):
        if self._timer is not None:
            self._timer.pause()
        return self.paused_at is not None

    def resume(self):
        if self._timer is not None:
            self._timer.resume()
        return self.pending is not None

    def mark_unavailable(self):
        """Face not operable (page away / locked): excluded, not paused."""
        if self._timer is not None:
            self._timer.mark_unavailable()
        return self._timer.state if self._timer else None

    def mark_available(self):
        if self._timer is not None:
            self._timer.mark_available()
        return self._timer.state if self._timer else None

    def _finish_without_judgment(self, outcome):
        if self.pending is None:
            return None
        record = {"outcome": outcome, "question_id": self.pending[0]["id"],
                  "elapsed_ms": self.elapsed_ms(), "timing": self.timing(),
                  "preview": self.pending_preview,
                  "mode": self.mode, "attempt_id": None, "correct": None}
        self.outcomes.append(record)
        self.discard()
        return record

    def skip(self):
        return self._finish_without_judgment("skipped")

    def abandon(self):
        return self._finish_without_judgment("abandoned")

    def reveal_deferred(self, *, drafts):
        deferred, self.deferred = self.deferred, []
        return [r for r in (self.result(eid, drafts=drafts) for eid in deferred) if r]

    def pending_is_locked(self):
        return self.pending is not None and not self.can_practice(self.pending[0]["id"])

    def question_is_locked(self, question_id):
        """Step 5: panel reload re-checks a cached result/preview."""
        return bool(question_id) and not self.can_practice(question_id)

    def _record_result(self, question):
        self.training.record_result_exposure(
            question["id"], revision=question.get("revision", 1),
            entry_point="recognition_result", shown_scope="analysis",
            family_key=question_family_key(
                self.repo.with_family(question)
                if hasattr(self.repo, "with_family") else question),
            root_id=getattr(self.repo, "root_id", None))

    def _enriched(self, question):
        return self.repo.with_family(question) \
            if hasattr(self.repo, "with_family") else question

    @staticmethod
    def pool_allowed(question, *, family=None, role=None, allow_reserved=False):
        return pool_allowed(question, family=family, role=role,
                            allow_reserved=allow_reserved)

    def pool_options(self, module, *, drafts, preview=False):
        """Directed pools available in this module: (family, role, n).

        Reserved questions are never counted or offered."""
        # Full-module scan + per-row payload parse; cache per index stamp
        # (panel reload/showEvent asked on every entry).
        stamp = self.repo.index_stamp() if hasattr(self.repo, "index_stamp") else None
        key = (stamp, module, drafts, preview) if stamp and stamp[1] else None
        if key is not None and key in self._pool_options_cache:
            return self._pool_options_cache[key]
        counts = {}
        questions = self.repo.search(
            "question", module=module, drafts=drafts, limit=-1,
            matches=lambda item: bool(label_status(item, preview=preview)
                                      and is_gradable(item)
                                      and item.get("primary_node_id")))
        for question in questions:
            enriched = self._enriched(question)
            roles = enriched.get("partition_roles") or []
            families = enriched.get("partition_families") or []
            if len(set(families)) != 1 or len(set(roles)) != 1:
                continue
            family, role = families[0], roles[0]
            if role in (None, "reserved"):
                continue
            if self.pool_allowed(enriched, family=family, role=role):
                counts[(family, role)] = counts.get((family, role), 0) + 1
        result = tuple(sorted((family, role, n)
                                for (family, role), n in counts.items()))
        if key is not None:
            self._pool_options_cache = {key: result}
        return result

    def next_prompt(self, module, *, drafts, preview=False, mode="independent", timed=True, limit_s=None,
                    family=None, role=None):
        self.discard()
        self.mode = mode if mode in {"independent", "continuous"} else "independent"
        self.timed = bool(timed)
        self.limit_s = limit_s if timed else None
        nodes = {entry["meta"]["id"]: entry["meta"] for entry in
                 self.repo.search("node", module=module, drafts=drafts, limit=-1)}
        questions = [enriched for enriched in
                     (self._enriched(item) for item in self.repo.search(
                         "question", module=module, drafts=drafts, limit=-1,
                         matches=lambda item: bool(label_status(item, preview=preview) and is_gradable(item)
                                                   and item.get("primary_node_id"))))
                     if self.pool_allowed(enriched, family=family, role=role)]
        seen = self.seen.setdefault((module, drafts, family, role), set())
        self.rng.shuffle(questions)
        for question in sorted(questions, key=lambda item: item["id"] in seen):
            if not self.can_practice(question["id"]):
                continue
            reference = nodes.get(question["primary_node_id"])
            if reference is not None and reference.get("status") == "deprecated":
                continue
            candidate_nodes_pool = nodes
            if reference is None:
                node = self.repo.get("node", question["primary_node_id"], drafts=drafts)
                if not node or node["meta"].get("status") == "deprecated" \
                        or (module, node["meta"]["module"]) not in CROSS_MODULE_PRIMARY:
                    continue
                reference = node["meta"]
                candidate_nodes_pool = {**nodes, reference["id"]: reference}
            candidates = candidate_nodes(candidate_nodes_pool, reference,
                                         question.get("related_node_ids"), self.rng)
            if not candidates:
                continue
            group, materials = question_materials(self.repo, question, drafts=drafts)
            if (question.get("group_id") and not group) or any(item is None for item in materials.values()):
                continue
            if question["id"] in seen:
                if family is not None or role is not None:
                    # Directed pool (e.g. teaching 3): never repeat a
                    # presented question within the session; exhausted
                    # pool returns None instead of cycling.
                    continue
                seen.clear()
            seen.add(question["id"])
            self.pending = (question, candidates, monotonic())
            self._timer = StageTimer()
            # P0-06: presentation is exposure (preview included: face seen).
            self.training.record_exposure(question["id"],
                                          revision=question.get("revision", 1),
                                          source="recognition",
                                          root_id=getattr(self.repo, "root_id", None),
                                          family_key=question_family_key(question))
            self.pending_preview = label_status(question, preview=preview) == "preview_exam_draft"
            face = prompt(question, materials.values(), candidates)
            face.update({"mode": self.mode, "timed": self.timed, "limit_s": self.limit_s})
            return face
        return None

    def submit(self, choice, rationale, *, module, drafts, preview=False, confidence=None):
        if self.pending is None:
            raise ValueError("请先开始一道辨型练习。")
        question, candidates, started = self.pending
        if type(choice) is not int or not 0 <= choice < len(candidates):
            raise ValueError("请先选择一个主考点。")
        if confidence is not None and confidence not in {1, 2, 3}:
            raise ValueError("信心须为 1（猜测）/2（较有把握）/3（确定）。")
        if self.paused_at is not None:
            raise ValueError("已暂停，请先继续。")
        if self._timer is not None and self._timer.state == "unavailable":
            raise ValueError("当前不可操作，请先回到本题。")
        if self.timed and self.limit_s and self.elapsed_ms() > self.limit_s * 1000:
            record = self._finish_without_judgment("timeout")
            return {**record, "id": "timeout-" + uuid4().hex, "deferred": False,
                    "reference_title": None, "selected_title": None, "can_solve": False}
        identifier = question["id"]
        if self.pending_is_locked():
            self.discard()
            raise ValueError("本题属于尚未交卷的模考。")
        current = self.repo.get("question", identifier, drafts=drafts)
        if current is not None:
            # Pending question carries partition enrichment from
            # next_prompt; enrich the fresh copy the same way or the
            # equality check below always fails for registered
            # questions (teaching pool included) and submit bounces.
            current = self._enriched(current)
        reference = self.repo.get("node", question["primary_node_id"], drafts=drafts)
        allowed = (not reference or reference["meta"]["module"] == module
                   or (module, reference["meta"]["module"]) in CROSS_MODULE_PRIMARY)
        if current != question or not reference or not allowed or question["module"] != module:
            self.discard()
            raise ValueError("题目或学习范围已变化，请重新抽题。")
        reference_id = question["primary_node_id"]
        titles = dict(candidates)
        if titles[reference_id] != reference["meta"]["title"]:
            self.discard()
            raise ValueError("参考考点已更新，请重新抽题。")
        selected_id = candidates[choice][0]
        if self.pending_preview:
            if not preview:
                self.discard()
                raise ValueError("预览辨型未开启，请重新抽题。")
            basis = next((link.get("reason") for link in question.get("node_links") or []
                          if link.get("node_id") == reference_id and link.get("reason")), None)
            result = {
                "id": "preview-" + uuid4().hex, "preview": True,
                "question_id": identifier, "question_revision": question.get("revision", 1),
                "module": module, "selected_node_id": selected_id,
                "selected_title": titles[selected_id],
                "reference_node_id": reference_id, "reference_title": titles[reference_id],
                "verification": "preview_exam_draft", "source_status": question["status"],
                "rationale": rationale.strip()[:400], "basis": basis,
                "correct": int(selected_id == reference_id),
                "elapsed_ms": self.elapsed_ms(), "timing": self.timing(),
                "confidence": confidence, "outcome": "submitted",
                "mode": self.mode, "hinted": self.mode == "independent",
                "attempt_id": None, "answered": None, "answer_correct": None,
                "can_solve": False,
            }
            self.outcomes.append({"outcome": "submitted", "question_id": identifier,
                                  "elapsed_ms": result["elapsed_ms"], "timing": result["timing"],
                                  "preview": True,
                                  "mode": self.mode, "confidence": confidence})
            self.discard()
            if self.mode == "continuous":
                return {"id": result["id"], "deferred": True, "preview": True,
                        "correct": None, "reference_title": None, "can_solve": False,
                        "outcome": "submitted", "elapsed_ms": result["elapsed_ms"]}
            self._record_result(question)  # reference/basis revealed
            return result
        event_id = uuid4().hex
        timing = self.timing()
        with self.training._connection() as conn:
            conn.execute("""INSERT INTO recognition_events(
                         id,question_id,question_revision,module,candidate_nodes,selected_node_id,
                         reference_node_id,reference_title,verification,source_status,rationale,correct,elapsed_ms,
                         active_ms,paused_ms,unavailable_ms
                         ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (event_id, identifier, question.get("revision", 1), module, canonical(candidates),
                          selected_id, reference_id, titles[reference_id], label_status(question),
                          question["status"], rationale.strip()[:400],
                          int(selected_id == reference_id), timing["active_ms"],
                          timing["active_ms"], timing["paused_ms"], timing["unavailable_ms"]))
        self.confidences[event_id] = confidence
        self.outcomes.append({"outcome": "submitted", "question_id": identifier,
                              "elapsed_ms": self.elapsed_ms(), "timing": timing, "preview": False,
                              "mode": self.mode, "confidence": confidence})
        self.discard()
        if self.mode == "continuous":
            self.deferred.append(event_id)
            return {"id": event_id, "deferred": True, "preview": False,
                    "correct": None, "reference_title": None, "can_solve": False,
                    "outcome": "submitted"}
        result = self.result(event_id, drafts=drafts)
        if result:
            result.update({"confidence": confidence, "outcome": "submitted",
                           "mode": "independent", "hinted": True})
        return result

    def result(self, event_id, *, drafts):
        # P0-05: continuous-mode results stay deferred until explicit reveal;
        # page switches / reload must not surface correctness early.
        if event_id in self.deferred:
            return {"id": event_id, "deferred": True, "preview": False,
                    "correct": None, "reference_title": None, "can_solve": False,
                    "outcome": "submitted"}
        with self.training._connection() as conn:
            row = conn.execute("""SELECT r.*,a.submitted_at AS answered,a.correct AS answer_correct
                               FROM recognition_events r LEFT JOIN attempts a ON a.id=r.attempt_id
                               WHERE r.id=?""", (event_id,)).fetchone()
        if (not row or (row["source_status"] != "published" and not drafts)
                or not self.can_practice(row["question_id"])):
            return None
        result = dict(row)
        result["timing"] = row_timing(row)
        result["selected_title"] = dict(json.loads(row["candidate_nodes"]))[row["selected_node_id"]]
        question = self.repo.get("question", row["question_id"], drafts=drafts)
        result["can_solve"] = bool(question and is_gradable(question)
                                   and (row["attempt_id"]
                                        or (question.get("revision", 1) == row["question_revision"]
                                            and question.get("primary_node_id") == row["reference_node_id"])))
        # Reference title revealed on the result page (deferred path
        # returns above and records nothing).
        self._record_result(question or {"id": row["question_id"],
                                         "revision": row["question_revision"]})
        return result

    def preview_gaps(self, module, *, drafts, limit=50):
        """Browsable faces+gap reasons for questions excluded from judging.

        A5-06: unclassified / stale or deprecated node / disputed answer /
        missing material may be inspected, never judged right or wrong.
        Exam-locked questions are shielded entirely (not even listed).
        """
        gaps = []
        questions = self.repo.search("question", module=module, drafts=drafts, limit=-1)
        for question in questions:
            if not self.can_practice(question["id"]):
                continue
            # Gap listing shows the stem: reserved faces stay hidden.
            if not self.pool_allowed(self._enriched(question)):
                continue
            reasons = []
            if question.get("classification_status") == "unclassified" or not question.get("primary_node_id"):
                reasons.append("unclassified")
            elif label_status(question, preview=True) == "preview_exam_draft":
                node = self.repo.get("node", question["primary_node_id"], drafts=drafts)
                if not node:
                    reasons.append("node_missing")
                elif node["meta"].get("status") == "deprecated":
                    reasons.append("node_deprecated")
            if not is_gradable(question):
                reasons.append("answer_" + str(question.get("answer_status", "unknown")))
            group, materials = question_materials(self.repo, question, drafts=drafts)
            if (question.get("group_id") and not group) or any(item is None for item in materials.values()):
                reasons.append("material_missing")
            if reasons:
                gaps.append({"question_id": question["id"], "reasons": tuple(reasons),
                             "stem": question["stem"], "status": question["status"]})
            if len(gaps) >= limit:
                break
        return gaps

    def latest_unfinished(self, module, *, drafts):
        with self.training._connection() as conn:
            rows = conn.execute("""SELECT r.id FROM recognition_events r
                                LEFT JOIN attempts a ON a.id=r.attempt_id
                                WHERE r.module=? AND (r.source_status='published' OR ?) AND a.submitted_at IS NULL
                                  AND NOT EXISTS (SELECT 1 FROM selection_sessions s
                                                  WHERE s.recognition_event_id=r.id)
                                ORDER BY r.rowid DESC LIMIT 20""", (module, drafts)).fetchall()
        for row in rows:
            result = self.result(row["id"], drafts=drafts)
            if result and result["can_solve"]:
                return result
        return None
