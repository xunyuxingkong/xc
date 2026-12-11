"""Shared filters for the learning catalogue."""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class LearningScope:
    module: Optional[str] = None
    category_id: Optional[str] = None
    model_id: Optional[str] = None
    node_id: Optional[str] = None
    chapter_id: Optional[str] = None
    drafts: bool = False
    curriculum_id: Optional[str] = None

    def matches(self, meta):
        return all(value is None or meta.get(field) == value for field, value in (
            ("module", self.module), ("category_id", self.category_id),
            ("model_id", self.model_id), ("id", self.node_id),
        ))
