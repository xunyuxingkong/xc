"""Shared question material lookup and the scope of a single-question practice visit."""
from dataclasses import dataclass

from .scope import LearningScope


@dataclass(frozen=True)
class ExerciseContext:
    scope: LearningScope
    revision: int
    question_ids: tuple
    selection: tuple
    anchor: str


def question_materials(repo, question, *, drafts):
    group_id = question.get('group_id')
    group = repo.get('group', group_id, drafts=drafts) if group_id else None
    ids = dict.fromkeys([*(group or {}).get('material_ids', []), *question.get('material_ids', [])])
    return group, {identifier: repo.get('material', identifier, drafts=drafts) for identifier in ids}
