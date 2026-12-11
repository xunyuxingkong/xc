"""Learning projections from a single validated repository revision."""
from dataclasses import dataclass, field

from scripts.learning_validation import PREVIEW, VISIBLE

from .scope import LearningScope


@dataclass(frozen=True)
class LearningSnapshot:
    revision: int
    taxonomy: list
    entries: dict
    redirects: dict = field(default_factory=dict)

    def _visible(self, kind, scope):
        states = PREVIEW if scope.drafts else VISIBLE
        for entry in self.entries.get(kind, ()):
            meta = entry.get("meta", entry)
            if meta.get("status") in states and (scope.module is None or meta.get("module") == scope.module):
                yield entry

    def curricula(self, scope):
        return tuple(book for book in self._visible("curriculum", scope)
                     if not scope.curriculum_id or book["id"] == scope.curriculum_id)

    def chapter(self, scope):
        if scope.chapter_id:
            for book in self.curricula(scope):
                for chapter in book["chapters"]:
                    if chapter["id"] == scope.chapter_id:
                        return chapter
        return None

    def nodes(self, scope):
        nodes = {entry["meta"]["id"]: entry for entry in self._visible("node", scope)
                 if scope.matches(entry["meta"])}
        if scope.chapter_id:
            chapter = self.chapter(scope)
            order = chapter["node_ids"] if chapter else ()
        elif scope.curriculum_id:
            order = dict.fromkeys(key for book in self.curricula(scope)
                                  for chapter in book["chapters"] for key in chapter["node_ids"])
        else:
            order = (node["id"] for module in self.taxonomy for category in module["categories"]
                     for model in category["models"] for node in model["nodes"])
        return tuple(nodes[key] for key in order if key in nodes)

    def node(self, node_id, scope):
        return next((node for node in self.nodes(scope) if node["meta"]["id"] == node_id), None)

    def reference_page(self, scope, query="", *, kind=None, favorites=None, offset=0, limit=50):
        if offset < 0 or limit < 1:
            raise ValueError("分页范围无效")
        rows = []
        for node in self.nodes(scope):
            meta = node["meta"]
            for field in ("formula", "rule"):
                if kind and field != kind:
                    continue
                for item in meta.get(field + "s", []):
                    if favorites is not None and (field, item["id"]) not in favorites:
                        continue
                    fields = [meta["id"], meta["title"], *meta["aliases"], *meta["keywords"], *map(str, item.values())]
                    if query.casefold() in " ".join(fields).casefold():
                        rows.append({"kind": field, "node_id": meta["id"], "node_title": meta["title"],
                                     "status": meta["status"], "reference": item})
        return {"rows": rows[offset:offset + limit], "total": len(rows), "revision": self.revision}

    def exercises(self, scope):
        from xc.training import public_question

        ids = {node["meta"]["id"] for node in self.nodes(scope)}
        selected = {}
        for item in self._visible("question", scope):
            if (item.get("primary_node_id") in ids
                    or ids.intersection(item.get("related_node_ids", ()) or ())):
                selected.setdefault(item["id"], public_question(item))
        return tuple(selected[key] for key in sorted(selected))

    def exercise_page(self, scope, *, offset=0, limit=50):
        """Return a stable, answer-free page from this index revision."""
        if offset < 0 or limit < 1:
            raise ValueError("分页范围无效")
        rows = self.exercises(scope)
        return {"rows": rows[offset:offset + limit], "total": len(rows), "revision": self.revision}

    def comparisons(self, scope):
        ids = {node["meta"]["id"] for node in self.nodes(scope)}
        return tuple(item for item in self._visible("comparison", scope)
                     if any(entry["node_id"] in ids for entry in item["items"]))

    def demos(self, scope):
        ids = {node["meta"]["id"] for node in self.nodes(scope)}
        return tuple(item for item in self._visible("demo", scope) if item["node_id"] in ids)


class LearningCatalog:
    def __init__(self, repository):
        self.repository = repository

    def snapshot(self):
        return LearningSnapshot(*self.repository.learning_snapshot())
