"""Typed edges from visible nodes and their explicit indexed relationships."""
from dataclasses import dataclass

from ..knowledge_links import index_links
from .scope import LearningScope


@dataclass(frozen=True)
class Edge:
    target: str
    kind: str
    outgoing: bool


LABELS = {"prerequisite": "前置", "related": "关联", "link": "正文引用",
          "shared_question": "同题关联", "method": "通用方法"}


def relationships(snapshot, scope, center, can_reveal=None):
    global_scope = LearningScope(drafts=scope.drafts)
    nodes = {node["meta"]["id"]: node for node in snapshot.nodes(global_scope)}
    if center not in nodes:
        return nodes, ()
    forward, backward, resolve = index_links(nodes.values(), snapshot.redirects)
    edges = set()

    def outgoing(source):
        meta = nodes[source]["meta"]
        explicit = set()
        for kind, key in (("prerequisite", "prerequisites"), ("related", "related_nodes")):
            for identifier in meta.get(key, []):
                target = resolve(source, identifier)
                if target:
                    explicit.add((target, kind))
        described = {target for target, _ in explicit}
        return explicit | {(target, "link") for target in forward[source] - described}

    edges.update(Edge(target, kind, True) for target, kind in outgoing(center) if target != center)
    for source in backward[center] - {center}:
        edges.update(Edge(source, kind, False) for target, kind in outgoing(source) if target == center)
    edges.update(Edge(key, "method", True) for key in nodes[center]["meta"].get("methods", []))
    for question in snapshot.exercises(global_scope):
        ids = {question.get("primary_node_id"), *question.get("related_node_ids", [])} & nodes.keys()
        if center in ids and (can_reveal is None or can_reveal(question["id"])):
            edges.update(Edge(target, "shared_question", True) for target in ids - {center})
    return nodes, tuple(sorted(edges, key=lambda edge: (edge.target, edge.kind, not edge.outgoing)))
