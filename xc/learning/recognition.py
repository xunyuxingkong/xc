"""Model identification reconciled with curated question-to-knowledge links."""
import json
from random import Random
from time import monotonic
from uuid import uuid4

from ..projections import is_gradable
from ..repository import canonical
from .exercises import question_materials

# Keep in sync with scripts/validation.py: a question stays in its source module
# while only this whitelisted pair may point at another module's primary node.
CROSS_MODULE_PRIMARY = frozenset({("general_knowledge", "political_theory")})


def label_status(question):
    """Use reviewed labels, or original drafts in explicit preview mode."""
    if question["status"] in {"published", "verified"}:
        return "reviewed"
    if question["status"] == "draft" and (question.get("source") or {}).get("type") == "original":
        return "draft_original"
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
    }


class RecognitionService:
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
        return self.pending is not None and not self.can_practice(self.pending[0]["id"])

    def next_prompt(self, module, *, drafts):
        self.discard()
        nodes = {entry["meta"]["id"]: entry["meta"] for entry in
                 self.repo.search("node", module=module, drafts=drafts, limit=-1)}
        questions = self.repo.search("question", module=module, drafts=drafts, limit=-1,
                                     matches=lambda item: bool(label_status(item) and is_gradable(item)
                                                               and item.get("primary_node_id")))
        seen = self.seen.setdefault((module, drafts), set())
        self.rng.shuffle(questions)
        for question in sorted(questions, key=lambda item: item["id"] in seen):
            if not self.can_practice(question["id"]):
                continue
            reference = nodes.get(question["primary_node_id"])
            candidate_nodes_pool = nodes
            if reference is None:
                node = self.repo.get("node", question["primary_node_id"], drafts=drafts)
                if not node or (module, node["meta"]["module"]) not in CROSS_MODULE_PRIMARY:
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
                seen.clear()
            seen.add(question["id"])
            self.pending = (question, candidates, monotonic())
            return prompt(question, materials.values(), candidates)
        return None

    def submit(self, choice, rationale, *, module, drafts):
        if self.pending is None:
            raise ValueError("请先开始一道辨型练习。")
        question, candidates, started = self.pending
        if type(choice) is not int or not 0 <= choice < len(candidates):
            raise ValueError("请先选择一个主考点。")
        identifier = question["id"]
        if self.pending_is_locked():
            self.discard()
            raise ValueError("本题属于尚未交卷的模考。")
        current = self.repo.get("question", identifier, drafts=drafts)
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
        event_id = uuid4().hex
        with self.training._connection() as conn:
            conn.execute("""INSERT INTO recognition_events(
                         id,question_id,question_revision,module,candidate_nodes,selected_node_id,
                         reference_node_id,reference_title,verification,source_status,rationale,correct,elapsed_ms
                         ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (event_id, identifier, question.get("revision", 1), module, canonical(candidates),
                          selected_id, reference_id, titles[reference_id], label_status(question),
                          question["status"], rationale.strip()[:400],
                          int(selected_id == reference_id), int((monotonic() - started) * 1000)))
        self.discard()
        return self.result(event_id, drafts=drafts)

    def result(self, event_id, *, drafts):
        with self.training._connection() as conn:
            row = conn.execute("""SELECT r.*,a.submitted_at AS answered,a.correct AS answer_correct
                               FROM recognition_events r LEFT JOIN attempts a ON a.id=r.attempt_id
                               WHERE r.id=?""", (event_id,)).fetchone()
        if (not row or (row["source_status"] != "published" and not drafts)
                or not self.can_practice(row["question_id"])):
            return None
        result = dict(row)
        result["selected_title"] = dict(json.loads(row["candidate_nodes"]))[row["selected_node_id"]]
        question = self.repo.get("question", row["question_id"], drafts=drafts)
        result["can_solve"] = bool(question and is_gradable(question)
                                   and (row["attempt_id"]
                                        or (question.get("revision", 1) == row["question_revision"]
                                            and question.get("primary_node_id") == row["reference_node_id"])))
        return result

    def latest_unfinished(self, module, *, drafts):
        with self.training._connection() as conn:
            rows = conn.execute("""SELECT r.id FROM recognition_events r
                                LEFT JOIN attempts a ON a.id=r.attempt_id
                                WHERE r.module=? AND (r.source_status='published' OR ?) AND a.submitted_at IS NULL
                                ORDER BY r.rowid DESC LIMIT 20""", (module, drafts)).fetchall()
        for row in rows:
            result = self.result(row["id"], drafts=drafts)
            if result and result["can_solve"]:
                return result
        return None
