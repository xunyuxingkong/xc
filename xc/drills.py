"""Frozen drill sets over a paper, one slot, a knowledge node or one strategy.

A drill set is a *snapshot of membership*, not a second copy of the question
bank: it stores which question, at which revision, in which order. Answers are
still attempts in :mod:`xc.training`; a drill only remembers which position an
attempt belongs to, so the existing save/submit/history path keeps working.

What this module refuses to do:

- reorder or de-duplicate a paper because two slots share one question — the
  paper's own order is the point of a paper drill;
- score a slot whose question is missing, incomplete or disputed; those slots
  stay in the set and are explicitly skipped with a reason;
- treat reading (回学) as an answer.
"""
from uuid import uuid4

from .learning.browse import COMPLETENESS_LABELS, slot_number_label
from .learning.recognition import pool_allowed
from .learning.structure_comparison import classify_rows
from .projections import (answer_status_label, is_gradable, public_occurrence,
                          public_question, question_family_key)

SOURCE_KINDS = ("paper", "paper_excerpt", "occurrence", "node", "strategy")
ITEM_STATES = ("pending", "skipped", "answered")


class DrillService:
    def __init__(self, training, repository, can_practice=None):
        self.training = training
        self.repo = repository
        # Step 4: exam lock re-checked at creation and every read;
        # locked slots are marked ungradable and never shown/scored.
        self.can_practice = can_practice or (lambda _qid: True)

    def _locked(self, question_id):
        return bool(question_id) and not self.can_practice(question_id)

    def _reserved(self, question):
        """Fail-closed: system-assembled pools (node/strategy drills)
        never include reserved questions; presenting one would burn
        its unseen eligibility. Whole-paper / single-slot drills are
        the user's explicit paper choice and stay exempt, like a
        formal exam paper."""
        enriched = self.repo.with_family(question) \
            if hasattr(self.repo, "with_family") else question
        return not pool_allowed(enriched)

    # ---------- creation ----------

    def create_from_paper(self, paper_id, *, drafts=False):
        """Every slot of one paper, in paper order; an excerpt is labelled."""
        paper = self.repo.get("paper", paper_id, drafts=drafts)
        if not paper:
            raise KeyError(paper_id)
        slots = self.repo.paper_slots(paper_id, drafts=drafts, limit=None)["slots"]
        if not slots:
            raise ValueError("这卷还没有登记题位，无法组成题集。")
        complete = (paper.get("completeness") or "complete") == "complete"
        label = _paper_title(paper)
        items = []
        for payload in slots:
            slot = payload["slot"]
            question = payload["question"]
            reason = None
            if not question:
                reason = slot.get("reason") or "本卷没有这道题的记录"
            elif slot.get("completeness") != "present":
                reason = slot.get("reason") or f"题位{COMPLETENESS_LABELS.get(slot.get('completeness'), slot.get('completeness'))}，不可计分"
            elif not is_gradable(public_question(question)):
                reason = f"{answer_status_label(question)}，不可计分"
            items.append({
                "question_id": (question or {}).get("id"),
                "question_revision": (question or {}).get("revision"),
                "occurrence_id": slot["id"],
                "source_number": slot.get("source_number") or slot.get("slot_key"),
                "gradable": 0 if reason else 1,
                "skip_reason": reason,
            })
        return self._store("paper" if complete else "paper_excerpt", paper_id,
                           label + ("" if complete else "（节选）"),
                           paper.get("module"), items)

    def create_from_occurrence(self, occurrence_id, *, drafts=False):
        """One slot: the smallest drill, useful from a paper's reading pane."""
        slot = self.repo.get("occurrence", occurrence_id, drafts=drafts)
        if not slot:
            raise KeyError(occurrence_id)
        question = self.repo.get("question", slot.get("question_id") or "", drafts=drafts)
        if not question:
            raise ValueError("这个题位没有题目记录，无法单独组成题集。")
        reason = None
        if slot.get("completeness") != "present":
            reason = slot.get("reason") or f"题位{COMPLETENESS_LABELS.get(slot.get('completeness'), slot.get('completeness'))}，不可计分"
        elif not is_gradable(public_question(question)):
            reason = f"{answer_status_label(question)}，不可计分"
        items = [{
            "question_id": question["id"], "question_revision": question.get("revision"),
            "occurrence_id": occurrence_id,
            "source_number": slot.get("source_number") or slot.get("slot_key"),
            "gradable": 0 if reason else 1, "skip_reason": reason,
        }]
        paper = self.repo.get("paper", slot.get("paper_id") or "", drafts=drafts) or {}
        title = f"{_paper_title(paper)} · {slot_number_label(slot)}" if paper else f"题位 {occurrence_id}"
        return self._store("occurrence", occurrence_id, title, slot.get("module"), items)

    def create_from_node(self, node_id, *, drafts=False):
        """Questions whose primary or related node is this knowledge point."""
        node = self.repo.get("node", node_id, drafts=drafts)
        if not node:
            raise KeyError(node_id)
        meta = node.get("meta") or node
        module = meta.get("module")
        found = self.repo.search(
            "question", drafts=drafts, limit=-1,
            matches=lambda item: node_id in [item.get("primary_node_id"), *item.get("related_node_ids", [])])

        def order(item):
            return (item.get("primary_node_id") != node_id, item.get("difficulty") or 9, item["id"])

        questions = [public_question(item) for item in sorted(found, key=order)
                     if not self._reserved(item)]
        if not questions:
            raise ValueError("这个知识节点下没有可用题目，暂不能组成题集。")
        items = []
        for question in questions:
            reason = None if is_gradable(question) else f"{answer_status_label(question)}，不可计分"
            items.append({
                "question_id": question["id"], "question_revision": question.get("revision"),
                "occurrence_id": None, "source_number": None,
                "gradable": 0 if reason else 1, "skip_reason": reason,
            })
        return self._store("node", node_id, f"知识点 · {meta.get('title', node_id)}", module, items)

    def create_from_strategy(self, strategy_id, *, drafts=False):
        """Only verified, non-rejected applications of one strategy."""
        strategy = self.repo.get("strategy", strategy_id, drafts=drafts)
        if not strategy:
            raise KeyError(strategy_id)
        items, seen, cache = [], set(), {}
        for row in self.repo.strategy_questions(strategy_id, drafts=drafts):
            link, question = row["link"], row["question"]
            if not question:
                continue
            # P0-04: only the shared classify_rows verdict counts; a
            # conflicting preferred+rejected pair is unknown, not usable.
            if question["id"] not in cache:
                rows = self.repo.question_strategies(question["id"], drafts=drafts)
                full = self.repo.get("question", question["id"], drafts=drafts) or question
                cache[question["id"]] = {
                    item["link"]["id"] for item, bucket
                    in zip(rows, classify_rows(rows, full)) if bucket == "applicable"}
            if link["id"] not in cache[question["id"]]:
                continue
            if question["id"] in seen or self._reserved(question):
                continue
            seen.add(question["id"])
            full = self.repo.get("question", question["id"], drafts=drafts) or question
            reason = None if is_gradable(full) else f"{answer_status_label(full)}，不可计分"
            items.append({
                "question_id": full["id"], "question_revision": full.get("revision"),
                "occurrence_id": None, "source_number": None,
                "gradable": 0 if reason else 1, "skip_reason": reason,
            })
        if not items:
            raise ValueError("这条套路还没有经过验证的适用题目，暂不能组成题集。")
        return self._store("strategy", strategy_id,
                           f"套路 · {strategy.get('title', strategy_id)}", strategy.get("module"), items)

    def _store(self, source_kind, source_id, title, module, items):
        items = [{**item, "gradable": 0, "skip_reason": "模考锁定，交卷后重新组集"}
                 if item.get("gradable") and self._locked(item.get("question_id"))
                 else item for item in items]
        if source_kind not in SOURCE_KINDS:
            raise ValueError(f"未知题集来源 {source_kind}")
        set_id = "DRILL-" + uuid4().hex[:12].upper()
        with self.training._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT INTO drill_sets(id,source_kind,source_id,title,module,index_revision) "
                         "VALUES (?,?,?,?,?,?)",
                         (set_id, source_kind, source_id, title, module, self.repo.revision()))
            conn.executemany(
                "INSERT INTO drill_items(set_id,position,question_id,question_revision,occurrence_id,"
                "source_number,gradable,skip_reason,state) VALUES (?,?,?,?,?,?,?,?,?)",
                [(set_id, position, item["question_id"], item["question_revision"],
                  item["occurrence_id"], item["source_number"], item["gradable"],
                  item["skip_reason"], "skipped" if not item["gradable"] else "pending")
                 for position, item in enumerate(items, start=1)])
        return self.state(set_id)

    # ---------- reading and progress ----------

    def sets(self, limit=100):
        """Recent drill sets with a one-line progress summary, for 续做."""
        with self.training._connection() as conn:
            rows = conn.execute(
                """SELECT s.id, s.source_kind, s.source_id, s.title, s.module, s.created_at,
                          COUNT(i.position) AS total,
                          SUM(CASE WHEN i.state='answered' THEN 1 ELSE 0 END) AS answered,
                          SUM(CASE WHEN i.state='skipped' THEN 1 ELSE 0 END) AS skipped,
                          SUM(CASE WHEN i.state='pending' THEN 1 ELSE 0 END) AS pending,
                          SUM(CASE WHEN i.correct=1 THEN 1 ELSE 0 END) AS correct
                   FROM drill_sets s LEFT JOIN drill_items i ON i.set_id=s.id
                   GROUP BY s.id ORDER BY s.rowid DESC LIMIT ?""", (max(1, limit),)).fetchall()
        result = [dict(row) for row in rows]
        locked_sets = set()
        if result:
            marks = ",".join("?" * len(result))
            with self.training._connection() as conn:
                locked_sets = {row[0] for row in conn.execute(
                    f"SELECT DISTINCT set_id, question_id FROM drill_items "
                    f"WHERE set_id IN ({marks})", [row["id"] for row in result])
                    if self._locked(row[1])}
        for row in result:
            if row["id"] in locked_sets:
                row["correct"] = None
        return result

    def state(self, set_id):
        with self.training._connection() as conn:
            header = conn.execute("SELECT * FROM drill_sets WHERE id=?", (set_id,)).fetchone()
            if not header:
                raise KeyError(set_id)
            rows = conn.execute("SELECT * FROM drill_items WHERE set_id=? ORDER BY position",
                                (set_id,)).fetchall()
        items = [dict(row) for row in rows]
        for item in items:
            if self._locked(item.get("question_id")):
                item["correct"] = None
                item["locked"] = True
        pending = [item["position"] for item in items if item["state"] == "pending"]
        return {
            "id": header["id"], "source_kind": header["source_kind"],
            "source_id": header["source_id"], "title": header["title"],
            "module": header["module"], "created_at": header["created_at"],
            "index_revision": header["index_revision"], "status": header["status"],
            "total": len(items), "gradable": sum(1 for item in items if item["gradable"]),
            "answered": sum(1 for item in items if item["state"] == "answered"),
            "skipped": sum(1 for item in items if item["state"] == "skipped"),
            "correct": sum(1 for item in items if item.get("correct") == 1),
            "position": pending[0] if pending else None,
            "finished": not pending,
            "items": items,
        }

    def current(self, set_id):
        """The next unfinished slot, with its question as it stands now."""
        state = self.state(set_id)
        if state["position"] is None:
            return {**state, "item": None, "question": None}
        item = next(entry for entry in state["items"] if entry["position"] == state["position"])
        if self._locked(item.get("question_id")):
            return {**state, "item": item, "question": None, "locked": True,
                    "revision_drift": False}
        question = self.repo.get("question", item["question_id"] or "", drafts=True)
        if question and state["source_kind"] in ("node", "strategy") \
                and self._reserved(question):
            # Set created before the reserved gate: never present it.
            return {**state, "item": item, "question": None, "locked": True,
                    "reserved": True, "revision_drift": False}
        if question:
            self.training.record_exposure(
                question["id"], revision=question.get("revision", 1),
                source="drill_current",
                root_id=getattr(self.repo, "root_id", None),
                family_key=question_family_key(question))
        return {**state, "item": item,
                "question": public_question(question) if question else None,
                "revision_drift": bool(question) and question.get("revision") != item["question_revision"]}

    def item(self, set_id, position):
        with self.training._connection() as conn:
            row = conn.execute("SELECT * FROM drill_items WHERE set_id=? AND position=?",
                               (set_id, position)).fetchone()
        if not row:
            raise KeyError(f"{set_id}#{position}")
        return dict(row)

    def skip(self, set_id, position, reason=None):
        """An explicit skip: never counted as answered, never scored."""
        item = self.item(set_id, position)
        if self._locked(item.get("question_id")):
            raise ValueError("本题属于尚未交卷的模考。")
        if item["state"] != "pending":
            raise ValueError("这个题位已经处理过。")
        with self.training._connection() as conn:
            updated = conn.execute("UPDATE drill_items SET state='skipped', skip_reason=?, "
                         "updated_at=CURRENT_TIMESTAMP WHERE set_id=? AND position=? AND state='pending'",
                         (reason or item["skip_reason"] or "用户跳过", set_id, position))
            if not updated.rowcount:
                raise ValueError("这个题位已经处理过。")
            self.training.finish_drill(conn, set_id)
        return self.state(set_id)

    def record(self, set_id, position, attempt_id, correct):
        """Attach a submitted attempt to its position; the attempt stays the source of truth."""
        item = self.item(set_id, position)
        if self._locked(item.get("question_id")):
            raise ValueError("本题属于尚未交卷的模考。")
        if item["state"] == "skipped":
            raise ValueError("跳过的题位不计分。")
        if item["gradable"] != 1:
            raise ValueError("这个题位不可计分。")
        with self.training._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            attempt = conn.execute("SELECT * FROM attempts WHERE id=? AND submitted_at IS NOT NULL",
                                   (attempt_id,)).fetchone()
            if (not attempt or attempt["question_id"] != item["question_id"]
                    or attempt["revision"] != item["question_revision"] or bool(attempt["correct"]) != correct):
                raise ValueError("只能记录题目及修订一致的已提交作答。")
            updated = conn.execute("""UPDATE drill_items SET state='answered',attempt_id=?,correct=?,
                                      updated_at=CURRENT_TIMESTAMP WHERE set_id=? AND position=?
                                      AND state='pending' AND (attempt_id IS NULL OR attempt_id=?)
                                      AND NOT EXISTS (SELECT 1 FROM drill_items
                                                      WHERE attempt_id=? AND (set_id!=? OR position!=?))""",
                                   (attempt_id, attempt["correct"], set_id, position, attempt_id,
                                    attempt_id, set_id, position))
            if not updated.rowcount and (item["state"], item["attempt_id"]) != ("answered", attempt_id):
                raise ValueError("作答已绑定到其他题位，或这个题位已处理。")
            self.training.finish_drill(conn, set_id)
        return self.state(set_id)

    def back_to_study(self, set_id, position):
        """回学: where to read this question's knowledge point. No progress change."""
        item = self.item(set_id, position)
        question = self.repo.get("question", item["question_id"] or "", drafts=True)
        if not question:
            return {"node_id": None, "question_id": item["question_id"],
                    "reason": "题目记录不可用"}
        node_id = question.get("primary_node_id")
        node = self.repo.get("node", node_id or "", drafts=True)
        return {"node_id": node_id if node else None, "question_id": question["id"],
                "title": (node or {}).get("meta", {}).get("title") if node else None,
                "reason": None if node else "主知识点不可用"}


def _paper_title(paper):
    from .learning.browse import paper_label
    return paper_label(paper) if paper else "原卷"
